"""Photometric bundle fit with a single generated observation and novel-view constraints."""

import numpy as np
import torch
from scipy import ndimage
from texture import blur, cameras


def camera_update(view, twist):
    """Local rotation around the specimen center, translation in camera coordinates."""
    x, y, z = twist[:3].unbind()
    zero = x * 0
    cross = torch.stack([zero, -z, y, z, zero, -x, -y, x, zero]).reshape(3, 3)
    result = view.clone()
    result[:3, :3] = torch.matrix_exp(cross) @ view[:3, :3]
    result[:3, 3] = view[:3, 3] + twist[3:]
    return result


def soft_support(photo):
    # Fade ambiguous silhouette pixels, preserving holes and edge-on features.
    inside = np.any(photo != 120, axis=2)
    distance = ndimage.distance_transform_edt(inside) - ndimage.distance_transform_edt(
        ~inside
    )
    return np.clip(0.5 + distance / 4, 0, 1).astype("f")


def lowpass(image, width):
    return blur(image.permute(0, 3, 1, 2), width).permute(0, 2, 3, 1)


def optimize(xyz, rot, logs, alpha, sh, photo, steps=168, views=12):
    """Fit sizes, optical depth, centers and diffuse color after refining the camera.

    The anchor supplies high frequency detail. A rotating set of low resolution
    silhouette and color constraints discourages artifacts on the far side.
    """
    from anchor_fit import match_photo
    from gsplat.rendering import rasterization
    from runtime import load_cached_extension

    load_cached_extension()
    unit = 0.43 / np.ptp(xyz, 0).max()
    center = (xyz.min(0) + xyz.max(0)) * 0.5

    def tensor(v):
        return torch.as_tensor(v, dtype=torch.float32, device="cuda").contiguous()

    p, q, s, a, c = [
        tensor(v) for v in ((xyz - center) * unit, rot, np.exp(logs) * unit, alpha, sh)
    ]
    q = q.contiguous()

    def render(points, sigma, opacity, color, view, k, size):
        return rasterization(
            points,
            q,
            sigma,
            opacity,
            color,
            view,
            k,
            size,
            size,
            sh_degree=2,
            packed=True,
        )[:2]

    def match_render(color, view, k, size):
        return render(p, s, a, color, view, k, size)

    size = photo.shape[0]
    match = match_photo(match_render, c, photo, size)
    if not match:
        return xyz, logs, alpha, sh, {}
    initial, k, _, _ = match
    rgb = tensor(photo)[None] / 255
    matte = tensor(soft_support(photo))[None, :, :, None]
    twist = torch.zeros(6, device="cuda", requires_grad=True)
    ranges = tensor([0.17, 0.17, 0.13, 0.03, 0.03, 0.15])
    camera = torch.optim.Adam([twist], lr=0.055)
    side = 384
    target = torch.cat((rgb, matte), 3)
    target_small = torch.nn.functional.interpolate(
        target.permute(0, 3, 1, 2), size=(side, side), mode="area"
    ).permute(0, 2, 3, 1)
    small_k = k.clone()
    small_k[:2] *= side / size
    for step in range(48):
        pose = camera_update(initial, twist.tanh() * ranges)
        # Express the rotation as a point transform for renderers with no pose derivatives.
        points = p @ pose[:3, :3].T + pose[:3, 3]
        points = (points - initial[:3, 3]) @ initial[:3, :3]
        col, mask = render(points, s, a, c, initial[None], small_k[None], side)
        error = torch.cat((col + (1 - mask) * 120 / 255, mask), 3) - target_small
        loss = (
            lowpass(error, 13 if step < 20 else 5).abs().mean()
            + 0.0004 * twist.square().mean()
        )
        camera.zero_grad(set_to_none=True)
        loss.backward()
        camera.step()
        if step in (22, 36):
            camera.param_groups[0]["lr"] *= 0.38
    view = camera_update(initial, twist.detach().tanh() * ranges).contiguous()[None]
    from contact import relax

    relaxed, contacts = relax(
        p.cpu().numpy(),
        alpha,
        view[0].cpu().numpy(),
        k.cpu().numpy(),
        matte[0, :, :, 0].cpu().numpy(),
    )
    p = tensor(relaxed)
    ref_color, ref_mask = render(p, s, a, c, view, k[None], size)
    initial_error = (ref_mask - matte).abs().mean()
    # Trust boundaries and broad color where the projected and observed materials agree.
    diff = (
        lowpass(ref_color + (1 - ref_mask) * 120 / 255 - rgb, 19)
        .abs()
        .mean(3, keepdims=True)
    )
    trust = (0.12 + 0.88 * torch.exp(-12 * diff.square())) * matte
    guards = []
    for v, intrinsics in cameras(side, views):
        col, mask = render(p, s, a, c, v, intrinsics, side)
        guards.append((v, intrinsics, col, mask))

    displacement = torch.zeros_like(p, requires_grad=True)
    radius = torch.zeros_like(s, requires_grad=True)
    density = torch.zeros_like(a, requires_grad=True)
    tint = torch.zeros_like(c[:, :1], requires_grad=True)
    optimizer = torch.optim.Adam(
        [displacement, radius, density, tint], lr=0.052, eps=1e-11
    )
    travel = (s.amax(1, keepdim=True) * 0.85).clamp(0.00045, 0.0024)

    def adjusted():
        return (
            p + travel * displacement.tanh(),
            s * torch.exp(0.26 * radius.tanh()),
            torch.sigmoid(a.logit(eps=1e-6) + 0.75 * density.tanh()),
            torch.cat([c[:, :1] + 0.78 * tint.tanh(), c[:, 1:]], 1),
        )

    for step in range(steps):
        optimizer.param_groups[0]["lr"] = 0.055 * (1 - 0.9 * step / steps)
        params = adjusted()
        if step % 3 == 2:
            v, intrinsics, baseline, silhouette = guards[(step // 3) % views]
            pred, mask = render(*params, v, intrinsics, side)
            loss = (
                0.58 * (mask - silhouette).abs().mean()
                + 0.35 * lowpass(pred - baseline, 5).abs().mean()
            )
        else:
            pred, mask = render(*params, view, k[None], size)
            error = pred + (1 - mask) * 120 / 255 - rgb
            detail = error - lowpass(error, 5)
            loss = (trust * (error.abs() + 0.65 * detail.abs())).mean() + 0.30 * (
                mask - matte
            ).abs().mean()
        loss += 0.0025 * displacement.square().mean() + 0.00055 * (
            radius.square().mean() + density.square().mean() + tint.square().mean()
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    with torch.no_grad():
        pos, scale, opacity, coeff = adjusted()
        _, final_mask = render(pos, scale, opacity, coeff, view, k[None], size)
        stats = {
            "contacts": contacts,
            "back": (-view[0, 2, :3]).cpu().tolist(),
            "silhouette_before": initial_error.item(),
            "silhouette_after": (final_mask - matte).abs().mean().item(),
            "displacement": ((pos - p).norm(dim=1).mean() / 0.43).item(),
        }
    return (
        pos.detach().cpu().numpy() / unit + center,
        torch.log(scale.detach() / unit).cpu().numpy(),
        opacity.detach().cpu().numpy(),
        coeff.detach().cpu().numpy(),
        stats,
    )
