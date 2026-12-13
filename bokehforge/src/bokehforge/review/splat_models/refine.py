"""Adaptive subdivision in the decoded principal frames."""

import numpy as np
from scipy.spatial.transform import Rotation


def subdivide(xyz, sh, alpha, logs, rot, budget=595_000, *, priority=None):
    """Resolve the widest opaque elliptical footprints in the decoder's own tangent frames."""
    sigma = np.exp(logs)
    axes = np.argsort(sigma, axis=1)[:, 1:]
    radii = np.take_along_axis(sigma, axes, 1)
    weight = radii.prod(1) * alpha
    limit = (budget - len(xyz)) // 3
    candidates = np.flatnonzero(
        (alpha > 0.32) & (radii[:, 1] > 0.0018 * np.ptp(xyz, 0).max())
    )
    if priority is not None:
        weight *= priority
        candidates = np.flatnonzero(
            (alpha > 0.21)
            & (radii[:, 1] > 0.00085 * np.ptp(xyz, 0).max())
            & (priority > 0.002)
        )
    if limit <= 0 or len(candidates) == 0:
        return xyz, sh, alpha, logs, rot
    ids = candidates[np.argsort(-weight[candidates], kind="stable")[:limit]]
    keep = np.ones(len(xyz), bool)
    keep[ids] = False
    frames = (
        Rotation.from_quat(rot[ids], scalar_first=True).as_matrix().transpose(0, 2, 1)
    )
    tangent = np.take_along_axis(frames, axes[ids, :, None], axis=1)
    # Match projected second moments. Near saturation the children overlap more
    # to avoid turning a dense opaque surface into a translucent screen.
    shrink = 0.61 + 0.09 * alpha[ids]
    displacement = np.sqrt(1 - shrink**2)
    signs = np.array([[-1, -1], [-1, 1], [1, -1], [1, 1]], dtype="f")
    offsets = np.einsum(
        "ki,nij,ni->nkj", signs, tangent, radii[ids] * displacement[:, None]
    )
    child_logs = logs[ids].copy()
    child_logs[np.arange(len(ids))[:, None], axes[ids]] += np.log(shrink[:, None])
    transmission = 1 - alpha[ids]
    child_alpha = 1 - transmission ** (1 / (4 * shrink**2))
    index = np.r_[np.flatnonzero(keep), np.repeat(ids, 4)]
    points = xyz[index]
    points[keep.sum() :] += offsets.reshape(-1, 3)
    scales = np.concatenate([logs[keep], child_logs.repeat(4, 0)])
    opacity = np.r_[alpha[keep], child_alpha.repeat(4)]
    return points, sh[index], opacity, scales, rot[index]
