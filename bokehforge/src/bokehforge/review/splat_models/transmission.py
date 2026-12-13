"""Estimate optical depth of transparent bodies and thin membranes across views."""

import re

import numpy as np
import torch
from harmonics import DC
from scipy.spatial import cKDTree
from texture import cameras


def membrane(xyz, alpha):
    """Detect locally thin sheets, rejecting isolated rods and closed solids."""
    span = np.ptp(xyz, axis=0).max()
    cells, ids = np.unique(
        np.round((xyz - xyz.min(0)) * (128 / span)).astype(int),
        axis=0,
        return_inverse=True,
    )
    occupied = np.bincount(ids, weights=alpha) > 0.34
    sample = cells[occupied]
    if len(sample) < 64:
        return np.zeros(len(xyz), "f")
    tree = cKDTree(sample)
    scores = np.zeros(len(cells), "f")
    for start in range(0, len(cells), 4096):
        block = slice(start, start + 4096)
        dist, idx = tree.query(cells[block], k=64, workers=4)
        weight = np.exp(-0.5 * (dist / 4) ** 2)
        weight /= weight.sum(1, keepdims=True).clip(1e-10)
        cloud = sample[idx].astype("f")
        cloud -= np.einsum("ij,ijk->ik", weight, cloud)[:, None]
        small, middle, large = np.linalg.eigvalsh(
            (cloud.transpose(0, 2, 1) * weight[:, None]) @ cloud
        ).T
        plane = np.clip(1.3 - 4 * small / middle.clip(0.1), 0, 1)
        spread = np.clip((middle / large.clip(0.1) - 0.16) / 0.42, 0, 1)
        scores[block] = plane * spread * np.clip(1.5 - dist[:, 0] / 2, 0, 1)
    from filaments import coverage

    return scores[ids] * (1 - coverage(xyz, alpha, np.arange(len(xyz))))


def prior(xyz, alpha, dc, prompt):
    if not re.search(
        r"\b(translucent|transparent|crystal|glass|clear|see-through)\b",
        prompt,
        re.IGNORECASE,
    ):
        return None
    rgb = (0.5 + dc * DC).clip(0, 1)
    # Preserve veins, dark inclusions and absorbing edges.
    light = np.clip((rgb.mean(1) - 0.12) / 0.49, 0, 1)
    if re.search(r"\b(glass|crystal)\b", prompt, re.IGNORECASE):
        return 0.12 + 0.25 * light
    return 0.62 * membrane(xyz, alpha) * light * (1 - 0.68 * np.ptp(rgb, axis=1))


def fit(xyz, rot, logs, alpha, dc, prompt, views=18, *, glass_strength=1.0):
    """Fit one extinction coefficient per Gaussian to the desired layer transmittance."""
    from gsplat.rendering import rasterization

    transparency = prior(xyz, alpha, dc, prompt)
    if transparency is not None and re.search(
        r"\b(glass|crystal)\b", prompt, re.IGNORECASE
    ):
        transparency *= glass_strength
    if transparency is None:
        return alpha, {}
    idx = np.flatnonzero(transparency > 0.035)
    if len(idx) < 64:
        return alpha, {}
    scale = 0.41 / np.ptp(xyz, axis=0).max()
    points = (xyz - 0.5 * (xyz.max(0) + xyz.min(0))) * scale
    p, q, s, a, f = [
        torch.as_tensor(x[idx], dtype=torch.float32, device="cuda").contiguous()
        for x in (points, rot, np.exp(logs) * scale, alpha, transparency)
    ]
    colors = torch.stack([f, torch.ones_like(f)], 1)

    def image(pose, opacity):
        return rasterization(p, q, s, opacity, colors, *pose, 512, 512, packed=True)[0][
            0
        ]

    targets = []
    for pose in cameras(512, views):
        frame = image(pose, a)
        targets.append((pose, frame[:, :, 1] - frame[:, :, 0]))
    delta = torch.zeros_like(a, requires_grad=True)
    opt = torch.optim.Adam([delta], lr=0.13, eps=1e-11)

    def adjusted():
        strength = (2.4 * f).clamp(0, 1)
        ratio = torch.exp(-strength * (1.55 + 1.45 * delta.tanh()))
        return (0.002 + a * ratio).minimum(a)

    for iteration in range(6):
        opt.param_groups[0]["lr"] = 0.14 * 0.77**iteration
        for pose, goal in targets:
            error = image(pose, adjusted())[:, :, 1] - goal
            loss = error.square().mean() + 0.00008 * delta.square().mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
    result = alpha.copy()
    result[idx] = adjusted().detach().cpu().numpy()
    return result, {
        "samples": len(idx),
        "mean_ratio": float((result[idx] / alpha[idx]).mean()),
    }
