"""Bake two-interface transmission and thickness into angular coefficients."""

import numpy as np
import torch
from scipy.ndimage import gaussian_filter
from torch.nn.functional import normalize


@torch.no_grad()
def trace(points, normal, alpha, views, index=1.51, side=128):
    pitch = (side - 6) / np.ptp(points, axis=0).max()
    cells = np.rint((points - points.min(0)) * pitch).astype(int) + 3
    grid = np.ravel_multi_index(cells.T, (side,) * 3)
    active, labels = np.unique(grid, return_inverse=True)
    volume = np.zeros((side**3, 4), "f")
    values = np.column_stack([alpha, normal * alpha[:, None]])
    np.add.at(volume, grid, values)
    volume = gaussian_filter(volume.reshape((side,) * 3 + (4,)), (0.95, 0.95, 0.95, 0))
    volume = torch.as_tensor(volume.reshape(-1, 4), device="cuda")
    locations = torch.as_tensor(
        np.array(np.unravel_index(active, (side,) * 3)).T.copy(),
        device="cuda",
        dtype=torch.float32,
    )
    directions = torch.as_tensor(views, device="cuda")
    flux = []
    for start in range(0, len(active), 4096):
        pos = locations[start : start + 4096, None]
        n = normalize(volume[active[start : start + 4096], 1:], dim=-1)[:, None]
        dot = (directions * n).sum(-1, keepdim=True)
        entering = (
            -directions / index
            + (dot.abs() / index - (1 - (1 - dot**2) / index**2).sqrt())
            * n
            * dot.sign()
        )
        # Choose the farthest supported wall beyond the launch footprint.
        length = torch.zeros_like(dot)
        wall = torch.zeros_like(entering)
        for step in range(5, side + 1, 2):
            cell = (pos + entering * step).round().int().clamp_(0, side - 1)
            x, y, z = cell.unbind(-1)
            target = volume[(x * side + y) * side + z]
            valid = target[..., :1] > 0.055
            wall = torch.where(valid, target[..., 1:], wall)
            length = torch.where(valid, float(step), length)
        wall = normalize(wall, dim=-1)
        inc = (entering * wall).sum(-1, keepdim=True)
        disc = 1 - index**2 * (1 - inc**2)
        leaving = (
            entering * index
            + (disc.clamp_min(0).sqrt() - index * inc.abs()) * wall * inc.sign()
        )
        panel = (leaving * leaving.new_tensor([-0.48, -0.64, 0.60])).sum(
            -1, keepdim=True
        )
        value = (
            0.28 + 0.92 * panel.clamp_min(0) ** 5 + 0.19 * leaving[..., 2:]
        ) * torch.exp(-length / side)
        value = torch.where(disc > 0, value, 0.04)
        flux.append(torch.where(length > 0, value, 0.19).squeeze(-1).cpu().numpy())
    return np.vstack(flux), labels
