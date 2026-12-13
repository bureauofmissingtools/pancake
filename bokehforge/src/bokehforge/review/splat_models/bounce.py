"""Estimate how much diffuse studio light reaches either side of a thin surface."""

import numpy as np
import torch
import torch.nn.functional as F
from harmonics import DC, basis, sampling_directions


def trace(xyz, alpha, *, size=128, rays=128, device="cuda"):
    """Trace widening cones through the asset's own extinction volume.

    Start outside the first four voxels to skip the current surface. Coarse
    levels cover samples between distant march steps. A hemisphere behind a
    thin wall can have a different incident flux than the one in front.
    """
    step = (size - 7) / np.ptp(xyz, axis=0).max()
    cells = np.rint((xyz - xyz.min(0)) * step).astype(np.int32) + 3
    nodes, labels = np.unique(cells, axis=0, return_inverse=True)
    density = np.bincount(labels, weights=alpha)
    grid = np.zeros((size,) * 3, "f")
    grid[tuple(nodes.T)] = 1 - np.exp(-density * 0.63)
    volume = torch.as_tensor(grid, device=device)[None, None]
    volume = F.max_pool3d(volume, 3, 1, 1)
    levels = [volume]
    for _ in range(4):
        v = levels[-1]
        levels.append(0.76 * F.max_pool3d(v, 2) + 0.24 * F.avg_pool3d(v, 2))
    directions = sampling_directions(rays).astype("f")
    dirs = torch.as_tensor(directions, device=device).flip(-1)
    pos = torch.as_tensor(nodes, device=device, dtype=torch.float32).flip(-1)
    transmission = []
    for block in pos.split(4096):
        log_t = block.new_zeros(len(block), rays)
        for level, distances in enumerate(
            (
                (5, 7, 9),
                (12, 15, 18, 21),
                (25, 30, 35, 40),
                (47, 55, 63, 71),
                (83, 97, 111, 125, 139),
            )
        ):
            ds = block.new_tensor(distances)
            coords = (
                block[:, None, None] + dirs[None, :, None] * ds[None, None, :, None]
            )
            coord = (coords + 0.5) * (2 / size) - 1
            field = F.grid_sample(levels[level], coord[None], align_corners=False)[0, 0]
            log_t += torch.log1p(-0.94 * field.clamp(0, 1)).sum(-1)
        transmission.append(log_t.exp().cpu().numpy())
    return np.vstack(transmission), labels, directions


def irradiance(normal, transmission, labels, directions):
    """Cosine-weighted visible fractions of the two hemispheres."""
    flux = np.empty((len(normal), 2), "f")
    for start in range(0, len(normal), 8192):
        part = slice(start, start + 8192)
        cos = normal[part] @ directions.T
        vis = transmission[labels[part]]
        for k, sign in enumerate((1, -1)):
            w = (cos * sign).clip(0, 1)
            flux[part, k] = (w * vis).sum(1) / w.sum(1).clip(1e-6)
    return flux


def modulation(normal, flux, degree):
    """Fit front and rear diffuse gains with a cubic angular transition."""
    gain = np.clip(0.13 + 1.12 * flux.clip(0, 1) ** 0.55, 0.13, 1)
    # f(x)=0.5+0.75*x-0.25*x^3 = 0.5+0.6 P1(x)-0.1 P3(x).
    # The SH addition theorem gives the coefficients in the 3DGS convention.
    coeff = basis(-normal)[:, : (degree + 1) ** 2].copy()
    coeff[:, 0] = gain.mean(1) / DC
    delta = gain[:, 0:1] - gain[:, 1:2]
    coeff[:, 1:4] *= delta * (4 * np.pi / 3) * (0.6 if degree == 3 else 0.5)
    coeff[:, 4:9] = 0
    if degree == 3:
        coeff[:, 9:] *= delta * (-0.1 * 4 * np.pi / 7)
    return coeff


def shade(xyz, alpha, normal, sh, degree, *, rays, strength):
    trans, ids, directions = trace(xyz, alpha, rays=rays)
    flux = irradiance(normal, trans, ids, directions)
    for start in range(0, len(normal), 8192):
        part = slice(start, start + 8192)
        lobe = modulation(normal[part], flux[part], degree)
        lobe[:, 0] -= 1 / DC
        rgb = (0.5 + DC * sh[part, 0]).clip(0, 1)
        sh[part] += strength * lobe[:, :, None] * rgb[:, None, :]
    return np.quantile(flux, [0.1, 0.5, 0.9], axis=0).tolist()
