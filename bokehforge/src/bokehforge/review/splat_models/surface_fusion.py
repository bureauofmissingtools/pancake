"""Fuse registered colors on connected tangent sheets in the capture frames."""

import cv2
import numpy as np
import torch
from filaments import direction_frame
from fresco import aligned, target
from harmonics import DC, unit
from lens import SIDE, parameters, reframe, tensor
from lighting import dielectric, separate, sweep
from PIL import Image
from runtime import stage
from studio import optics


def visible(area):
    """Prune only the least visible 0.08% of integrated projected area."""
    order = np.argsort(area, kind="stable")
    total = np.cumsum(area[order], dtype=float)
    return np.sort(order[np.searchsorted(total, 0.0008 * total[-1]) :])


def register(folder, i, rgb, mask):
    with Image.open(folder / f"edit-{i}.png") as image:
        photo = reframe(image.convert("RGB"), mask)
    return aligned(rgb, mask, photo, *target(rgb, mask, photo))


def correction(screen, colors, frame, ref, w, cosine):
    """Backproject edit residuals through the renderer's opacity weights."""
    delta = ref - frame
    fine = ref - cv2.GaussianBlur(ref, (0, 0), 1.55)
    residual = delta - 0.86 * cv2.GaussianBlur(delta, (0, 0), 11) + 0.90 * fine
    signal = np.concatenate([residual.clip(-0.32, 0.32), np.ones_like(w[..., None])], 2)
    grad = torch.autograd.grad(screen, colors, tensor(signal * w[..., None])[None])[0]
    return grad * (0.15 + 0.85 * cosine[:, None] ** 2)


def combine(observed):
    """Prefer the camera with strongest support at each Gaussian."""
    data = torch.stack(observed, 1)
    weight = data[:, :, 3]
    strength = weight.max(1).values
    winner = (weight / strength[:, None].clamp_min(1e-7)) ** 2.5
    fused = (winner[:, :, None] * data).sum(1)
    detail = fused[:, :3] / fused[:, 3:].clamp_min(1e-7)
    trust = strength / (strength + 0.42)
    return detail.cpu().numpy(), trust.cpu().numpy()


@torch.no_grad()
def patch(gpu, channels, pose, dirs, i, center, scale, rgb, ref, weight, rng, budget):
    """Lift opaque, front-facing pixels, rejecting jumps across silhouettes."""
    from gsplat.rendering import rasterization

    y, x = np.indices((SIDE, SIDE), dtype="f")
    frame, k = [v[0].cpu().numpy() for v in pose]
    result, mask, _ = rasterization(
        *gpu, channels, *pose, SIDE, SIDE, render_mode="RGB+ED", packed=True
    )
    data = result[0].cpu().numpy()
    mask = mask[0, :, :, 0].cpu().numpy()
    depth = data[:, :, -1]
    normal = unit(data[:, :, 3:6])
    pitch = depth / k[0, 0]
    span = cv2.dilate(depth, np.ones((3, 3), "f")) - cv2.erode(
        depth, np.ones((3, 3), "f")
    )
    good = (mask > 0.985) & (span < 12 * pitch)
    cosine = normal @ dirs[i]
    # Prefer one projection over an entire surface. Opposed/back views
    # can still contribute where the preferred projection is occluded.
    best = np.max(normal @ dirs.T, 2)

    quality = ((cosine - 0.29) * 2.9).clip(0, 1) * ((cosine - best + 0.32) * 4.2).clip(
        0, 1
    )
    good &= quality > 0.10
    if not good.any():
        return None
    # Compensate for fit and filter blur at two different wavelengths.
    band = ref - cv2.GaussianBlur(ref, (0, 0), 1.45)
    residual = ref - rgb
    mid = residual - cv2.GaussianBlur(residual, (0, 0), 10.0)
    offset = (1.02 * mid + 0.84 * band + 0.22 * residual) * weight[..., None]
    yy, xx = np.where(good)
    uv = np.column_stack([x[good] + 0.5 - k[0, 2], y[good] + 0.5 - k[1, 2]])
    ray = np.column_stack([uv / k[0, 0], np.ones(len(xx), "f")])
    # Locally regularize depth without crossing disocclusions.
    smooth = cv2.bilateralFilter(depth, 7, 4 * float(np.median(pitch[good])), 2)
    pos = (ray * (smooth[good] - 1.55 * pitch[good])[:, None] - frame[:3, 3]) @ frame[
        :3, :3
    ]

    ids = rng.choice(len(pos), min(len(pos), budget), replace=False)
    yy, xx = yy[ids], xx[ids]
    pick = yy, xx

    # Preserve the half precision samples used by the surface solve.
    def sample(values):
        return values[pick].astype("e").astype("f")

    norm = sample(normal)
    cos = sample(cosine)
    delta = sample(offset).clip(-0.30, 0.30)
    target_rgb = sample(rgb) + 0.78 * delta + 0.46 * delta.mean(1, keepdims=True)
    coeff = np.empty((len(ids), 16, 3), "f")
    coeff[:, 0] = (target_rgb.clip(0.01, 0.985) - 0.5) / DC
    coeff[:, 1:] = sample(data[:, :, 6:-1]).reshape(-1, 15, 3) * 1.12
    radius = pitch[pick] / scale * np.sqrt(len(pos) / len(ids)) * 0.70 / np.sqrt(cos)
    sigma = np.log(np.column_stack([radius, radius, 0.20 * radius]))
    opacity = 0.93 * sample(quality) ** 0.54
    sweep(coeff, norm, 0.065)
    opacity *= np.clip((cos - 0.32) * 3.1, 0.10, 1.0)
    return (
        pos[ids] / scale + center,
        coeff,
        opacity,
        sigma,
        direction_frame(unit(norm)).astype("f"),
    )


def fuse(folder, scene, area, n, prompt, seed, budget):
    """Fit a standalone angular field from the eight registered pose edits."""
    p, sh, a, s, q = scene
    metal, clear, smooth = optics(prompt)
    if clear:
        stage("Balancing transmission and internal reflections")
        return dielectric(p, sh, a, s, q, n)

    from gsplat.rendering import rasterization

    glossy = metal or smooth
    with np.load(folder / "scaffold.npz") as data:
        center, scale, poses = parameters(
            *(data[k] for k in ("xyz", "rot", "logs", "alpha", "sh")),
            axial=True,
            broad=True,
        )
    gpu = [tensor(v) for v in ((p - center) * scale, q, np.exp(s) * scale, a)]
    observed = []
    colors = tensor(
        np.column_stack([0.5 + DC * sh[:, 0], np.ones(len(p), "f")])
    ).requires_grad_()

    normals = tensor(n)
    rng = np.random.default_rng(seed)
    layers = []
    if not glossy:
        channels = tensor(
            np.column_stack((0.5 + DC * sh[:, 0], n, sh[:, 1:16].reshape(len(p), -1)))
        )
        dirs = np.stack([-v[0, 2, :3].cpu().numpy() for v, _ in poses])
    for i, pose in enumerate(poses):
        stage(f"Recovering surface detail ({i + 1}/{len(poses)})")
        screen, alpha, _ = rasterization(*gpu, colors, *pose, SIDE, SIDE, packed=True)
        mask = alpha.detach()[0, :, :, 0].cpu().numpy()
        frame = (
            screen.detach()[0, :, :, :3].cpu().numpy() + 0.65 * (1 - mask[..., None])
        ).clip(0, 1)

        ref, w = register(folder, i, frame, mask)
        cosine = (normals @ (-pose[0][0, 2, :3])).clamp(0, 1)
        observed.append(correction(screen, colors, frame, ref, w, cosine))
        if not glossy:
            layer = patch(
                gpu, channels, pose, dirs, i, center, scale, frame, ref, w, rng, budget
            )
            if layer is not None:
                layers.append(layer)
    delta, trust = combine(observed)
    if glossy:
        stage("Separating pigment and reflections")
        sh[:, 0] += 0.50 * delta * trust[:, None] / DC
        separate(p, sh, area, metal)
        return scene
    stage("Combining registered surface samples")
    keep = visible(area)
    core = (p[keep], sh[keep, :16], a[keep], s[keep], q[keep])
    sweep(core[1], n[keep], 0.065)
    core[1][:, 0] += 0.88 * delta[keep] * trust[keep, None] / DC
    return tuple(
        np.concatenate(v).astype("f", copy=False)
        for v in zip(core, *layers, strict=True)
    )
