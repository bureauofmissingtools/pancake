"""Choose which camera supplies fine structure over each visible patch."""

import torch
from torch.nn import functional as F


def preference(weights):
    """Sharpen a well-supported winner and leave ambiguous ties unchanged."""
    peak = weights.amax(1, keepdim=True)
    relative = weights / peak.clamp_min(1e-6)
    confidence = peak / (peak + 1.5)
    return 1 + confidence * (relative.pow(3) - 1)


def scatter(data):
    """RGB disagreement across cameras, excluding variation within each view."""
    mass = data[..., 3:]
    color = data[..., :3] / mass.clamp_min(1e-7)
    prob = mass / mass.sum(1, keepdim=True).clamp_min(1e-7)
    average = (color * prob).sum(1, keepdim=True)
    return ((color - average).square() * prob).sum(1).mean(1).sqrt()


def assign(p, q, s, a, observations, *, grid=96):
    """Estimate projected area after occlusion, pool in 3D, then project the allocation."""
    from gsplat.rendering import rasterization

    coords = (p / 0.23).clamp(-1, 1)
    x, y, z = (((coords + 1) * 0.5 * (grid - 1)).round().long()).T
    index = (z * grid + y) * grid + x
    size = observations[0][1].shape[0]

    def project(values, pose):
        return rasterization(p, q, s, a, values, *pose, size, size, packed=True)[0][0]

    evidence = []
    for pose, ref, w, _ in observations:
        probe = p.new_zeros((len(p), 4), requires_grad=True)
        screen = project(probe, pose)
        targets = torch.cat([ref, torch.ones_like(w[..., None])], 2) * w[..., None]
        visible = torch.autograd.grad(screen, probe, targets)[0]
        pooled = p.new_zeros((grid**3, 4))
        pooled.index_add_(0, index, visible)
        evidence.append(pooled)
    data = torch.stack(evidence, 1)
    overlap = (data[..., 3] > 0.7).sum(1) >= 2
    difference = scatter(data[overlap])
    volume = data[..., 3].T.reshape(1, -1, grid, grid, grid)
    # Blur before choosing a view. Independent per-splat choices create stipple.
    volume = F.avg_pool3d(volume, 3, stride=1, padding=1)
    areas = F.grid_sample(volume, coords.reshape(1, -1, 1, 1, 3), align_corners=True)
    owners = preference(areas[0, :, :, 0, 0].T)
    maps = []
    for i, (pose, _, _, _) in enumerate(observations):
        attenuate = project((1 - owners[:, i : i + 1]).contiguous(), pose)
        maps.append((1 - 0.91 * attenuate).clamp(0.09, 1))
    return maps, {
        "overlap_cells": int(overlap.sum()),
        "rms_between_views": float(difference.square().mean().sqrt())
        if difference.numel()
        else None,
    }
