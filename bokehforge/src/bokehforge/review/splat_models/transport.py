"""Measure view-dependent surface visibility."""

import numpy as np


def exposure(xyz, rot, scales, alpha, count):
    """Estimate directional access to studio light via the splat renderer's adjoint.

    Differentiating a sum of rendered pixels w.r.t. one splat's scalar emission
    gives its projected, transmittance-weighted area in each camera. A distant
    camera in a light's direction measures the same occlusion as incoming light.
    """
    import torch
    from gsplat.rendering import rasterization
    from texture import cameras

    size = 512
    center = (xyz.max(0) + xyz.min(0)) / 2
    scale = 0.40 / np.ptp(xyz, axis=0).max()
    p, q, s, a = [
        torch.as_tensor(v, dtype=torch.float32, device="cuda").contiguous()
        for v in ((xyz - center) * scale, rot, scales * scale, alpha)
    ]
    emission = torch.ones((len(p), 1), device="cuda", requires_grad=True)
    footprints, directions = [], []
    for view, k in cameras(size, count):
        # Move to a longer lens to reduce the perspective bias in the integral.
        view[0, 2, 3] *= 4
        k[0, :2, :2] *= 4
        image, _, _ = rasterization(
            p, q, s, a, emission, view, k, size, size, packed=True
        )
        (area,) = torch.autograd.grad(image.sum(), emission)
        footprints.append(area[:, 0])
        directions.append(-view[0, 2, :3])
    visibility = torch.stack(footprints, 1)
    dirs = torch.stack(directions)
    return visibility.cpu().numpy(), dirs.cpu().numpy()
