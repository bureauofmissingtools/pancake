"""Recover transparency on layered splat surfaces, including buried splats."""

import re

import numpy as np
import torch
from harmonics import DC
from texture import cameras
from transmission import membrane


def material(xyz, alpha, dc, prompt):
    """Estimate the transmissive fraction and the strength of local absorbers."""
    if not re.search(
        r"\b(translucent|transparent|crystal|glass|clear|see-through)\b",
        prompt,
        re.IGNORECASE,
    ):
        return None
    rgb = (0.5 + dc * DC).clip(0, 1)
    light = np.clip((rgb.mean(1) - 0.09) / 0.51, 0, 1)
    if re.search(r"\b(glass|crystal)\b", prompt, re.IGNORECASE):
        return np.ones_like(alpha), 0.055 + 0.155 * light
    thin = membrane(xyz, alpha)
    # Include inclusions and veins in the line integral. Their light absorption
    # should be higher even if a brighter layer occludes them at initialization.
    return np.clip((thin - 0.065) * 2.6, 0, 1), 0.05 + 0.75 * light * (
        1 - 0.63 * np.ptp(rgb, axis=1)
    )


def optical_depth(alpha, factor):
    """Estimate unsaturated column density from a low-opacity probe."""
    return -torch.log1p(-alpha.clamp(0, 0.99999)) / factor


def column(points, pose, depth):
    """Sample total extinction along the line of sight to each splat."""
    view, k = pose
    screen = (points @ view[0, :3, :3].T + view[0, :3, 3]) @ k[0].T
    uv = screen[:, :2] / screen[:, 2:].clamp_min(1e-6)
    xy = uv * (2 / depth.shape[-1]) - 1
    return torch.nn.functional.grid_sample(
        depth[None, None], xy[None, :, None], align_corners=False
    ).flatten()


def solve(xyz, rot, logs, alpha, dc, prompt, views=24):
    from gsplat.rendering import rasterization

    surface = material(xyz, alpha, dc, prompt)
    if surface is None:
        return alpha, {}
    support, transmission = surface
    idx = np.flatnonzero(support > 0.02)
    if len(idx) < 64:
        return alpha, {}
    scale = 0.41 / np.ptp(xyz, axis=0).max()
    pos = (xyz - (xyz.min(0) + xyz.max(0)) * 0.5) * scale
    p, q, s, a, w, t = [
        torch.as_tensor(v[idx], device="cuda", dtype=torch.float32).contiguous()
        for v in (pos, rot, np.exp(logs) * scale, alpha, support, transmission)
    ]
    channels = torch.stack([w * t, w, w], 1)

    def render(pose, opacity):
        color, mask, _ = rasterization(
            p, q, s, opacity, channels, *pose, 512, 512, packed=True
        )
        return color[0], mask[0, :, :, 0]

    targets = []
    factor = 0.08
    poses = list(cameras(512, views))
    # A low quantile approximates a short, near-normal path at each splat.
    # Rays piercing several sheets must transmit less than a single sheet.
    distances = []
    for pose in poses:
        _, thin = render(pose, a * factor)
        distances.append(column(p, pose, optical_depth(thin, factor)))
    typical = torch.stack(distances).quantile(0.06, dim=0)
    channels[:, 2] *= typical
    del distances
    for pose in poses:
        col, thin = render(pose, a * factor)
        _, full = render(pose, a)
        confidence = (col[:, :, 1] / thin.clamp_min(1e-4)).clamp(0, 1)
        avg = (col[:, :, 0] / col[:, :, 1].clamp_min(1e-4)).clamp(0, 1)
        base = col[:, :, 2] / col[:, :, 1].clamp_min(1e-4)
        length = (optical_depth(thin, factor) / base.clamp_min(0.5)).clamp(1, 3)
        goal = full * (1 - avg.pow(length) * confidence)
        targets.append((pose, goal, confidence, optical_depth(goal, 1.0)))
    bias = torch.zeros_like(a, requires_grad=True)
    opt = torch.optim.Adam([bias], lr=0.18, eps=1e-11)

    def adjusted():
        ratio = torch.exp(-w * (1.6 * t + 2.6 + bias).clamp(0, 6.0))
        return a * (0.985 * ratio + 0.015)

    for epoch in range(7):
        opt.param_groups[0]["lr"] = 0.16 * (0.74**epoch)
        for pose, goal, confidence, tau in targets:
            trial = adjusted()
            if epoch < 3:
                # Probe at reduced density before switching to exact compositing.
                _, mask = render(pose, trial * factor)
                err = torch.log1p(optical_depth(mask, factor)) - torch.log1p(tau)
            else:
                _, mask = render(pose, trial)
                err = mask - goal
            loss = (confidence * err.square()).mean() + 0.00008 * bias.square().mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
    result = alpha.copy()
    result[idx] = adjusted().detach().cpu().numpy()
    return result, {
        "samples": len(idx),
        "mean_ratio": float(np.mean(result[idx] / alpha[idx])),
    }
