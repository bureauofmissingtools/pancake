"""Measure the fit on a sheet of known transmittance and a dark inclusion."""

import numpy as np
import torch
from extinction import solve
from harmonics import DC
from runtime import load_cached_extension
from transmission import fit


def sheet():
    rng = np.random.default_rng(340)
    x, y = np.mgrid[-0.16:0.16:132j, -0.19:0.19:157j]
    points = np.stack([x, y, np.zeros_like(y)], 2).reshape(-1, 3).astype("f")
    xyz = np.tile(points, (3, 1)) + rng.normal(0, 0.00042, (3 * len(points), 3)).astype(
        "f"
    )
    q = np.tile(np.array([1.0, 0.0, 0.0, 0.0], "f"), (len(xyz), 1))
    logs = np.full_like(xyz, np.log(0.0019))
    alpha = np.full(len(xyz), 0.87, "f")
    dc = np.full_like(xyz, 0.17 / DC)
    dc[abs(xyz[:, 0]) < 0.01] = -0.38 / DC
    return xyz, q, logs, alpha, dc


def inspect(xyz, q, logs, alpha):
    from gsplat.rendering import rasterization

    p, r, s, w = [
        torch.as_tensor(t, device="cuda") for t in [xyz, q, np.exp(logs), alpha]
    ]
    view = torch.tensor(
        [
            [
                [0.0, 1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, -1.0, 1.0],
                [0.0, 0.0, 0.0, 1.0],
            ]
        ],
        device=p.device,
    )
    k = torch.tensor(
        [[[1024.0, 0.0, 256.0], [0.0, 1024.0, 256.0], [0.0, 0.0, 1.0]]], device=p.device
    )
    _, mask, _ = rasterization(
        p, r, s, w, torch.ones_like(w[:, None]), view, k, 512, 512, packed=True
    )
    t = 1 - mask[0, :, :, 0].cpu().numpy()
    return np.array([np.median(t[130:220, 120:390]), np.median(t[250:262, 120:390])])


if __name__ == "__main__":
    load_cached_extension()
    xyz, q, logs, alpha, dc = sheet()
    for method in [fit, solve]:
        out, _ = method(xyz, q, logs, alpha, dc, "a translucent flat sheet", views=16)
        assert np.isfinite(out).all() and np.all(out > 0) and np.all(out <= alpha)
        measurement = inspect(xyz, q, logs, out)
        print(method.__module__, measurement)
        if method is solve:
            np.testing.assert_allclose(
                measurement, [0.8, 0.05 + 0.75 * 0.03 / 0.51], atol=0.05
            )
