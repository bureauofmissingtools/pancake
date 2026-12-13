"""Generate a fine directional nap on surfaces described as fibrous."""

import re

import numpy as np
from harmonics import DC, basis, unit
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def nap_length(prompt):
    """Physical median length in metres, independent of the subject category."""
    if re.search(
        r"\b(fuzzy|furry|hairy|fluffy|fur|bristles|plush|downy)\b",
        prompt,
        re.IGNORECASE,
    ):
        return 0.00036
    if re.search(
        r"\b(felt|velvet|wool|woollen|woolen|knitted|fleece|suede)\b",
        prompt,
        re.IGNORECASE,
    ):
        return 0.00014
    return 0.0


def direction_frame(axis):
    # Put the long dimension along the last local axis.
    other = np.eye(3)[np.argmin(np.abs(axis), axis=1)]
    x = unit(np.cross(other, axis))
    return Rotation.from_matrix(np.stack([x, np.cross(axis, x), axis], axis=2)).as_quat(
        scalar_first=True
    )


def surface(xyz, idx, dc, alpha):
    """Orient along the locally least-changing direction of the fitted texture."""
    tree = cKDTree(xyz)
    luma = dc.mean(1) * DC + 0.5
    center = (xyz.min(0) + xyz.max(0)) / 2
    for i in range(0, len(idx), 8192):
        block = idx[i : i + 8192]
        dist, neighbors = tree.query(xyz[block], k=48, workers=4)
        w = alpha[neighbors] * np.exp(-1.5 * (dist / dist[:, -1:].clip(1e-9)) ** 2)
        w /= w.sum(1, keepdims=True).clip(1e-8)
        offsets = xyz[neighbors] - xyz[block, None]
        offsets -= np.einsum("ij,ijk->ik", w, offsets)[:, None]
        covariance = (offsets.transpose(0, 2, 1) * w[:, None]) @ offsets
        values, frame = np.linalg.eigh(covariance)
        normal = frame[:, :, 0]
        normal[((xyz[block] - center) * normal).sum(1) < 0] *= -1
        delta = luma[neighbors]
        delta = delta - (w * delta).sum(1, keepdims=True)
        gradient = np.einsum("ij,ijk->ik", w * delta, offsets)
        along = np.cross(normal, gradient)
        tangent = unit(
            np.where(
                np.linalg.norm(along, axis=1, keepdims=True) > 1e-9,
                along,
                frame[:, :, 2],
            )
        )
        confidence = (1 - values[:, 0] / values[:, 1].clip(1e-10)).clip(0, 1)
        contrast = np.sqrt((w * delta**2).sum(1))
        yield block, normal, tangent, confidence * np.clip(contrast / 0.12, 0, 1)


def grow(xyz, sh, alpha, logs, rot, job, *, budget=180000):
    """Grow curved filaments from opaque, textured surface samples. All samples
    inherit the local pigment and part of the source directional response.
    """
    length = nap_length(job["prompt"])
    if not length or len(xyz) < 48:
        return xyz, sh, alpha, logs, rot
    extent = np.ptp(xyz, 0).max()
    physical = job["extent_m"]
    median = min(0.022, length / physical) * extent
    rng = np.random.default_rng(job["seed"] ^ 0x5D8C0)
    area = np.exp(np.sort(logs, axis=1)[:, 1:].sum(1))
    support = (alpha > 0.58) & (area > 0)
    ids = np.flatnonzero(support)
    if not len(ids):
        return xyz, sh, alpha, logs, rot
    rate = alpha[ids] * np.sqrt(area[ids])
    ids = rng.choice(ids, min(budget, len(ids)), replace=False, p=rate / rate.sum())
    bulk = np.ones(len(xyz), "f")
    bulk[ids] = coverage(xyz, alpha, ids)
    ids = ids[bulk[ids] > 0.1]
    chunks = [[], [], [], [], []]
    for block, n, t, trust in surface(xyz, ids, sh[:, 0], alpha):
        trust = trust * bulk[block]
        good = trust > 0.105
        if not good.any():
            continue
        block, n, t, trust = [v[good] for v in (block, n, t, trust)]
        size = (len(block), 1)
        h = median * np.clip(rng.lognormal(0, 0.34, size), 0.38, 1.85)
        h *= 0.22 + 0.78 * bulk[block, None]
        # Bias the lay toward the direction away from the object's highest point.
        t = np.where(t[:, 2:] > 0.0, -t, t)
        d = unit(0.65 * n + 0.86 * t + rng.normal(0, 0.26, n.shape))
        bend = 0.33 * t - 0.22 * n + rng.normal(0, 0.09, n.shape)
        diameter = (extent * min(0.00058, 0.000011 / physical)) * rng.uniform(
            0.7, 1.25, size
        )
        color = sh[block].copy()
        color[:, 1:] *= 0.62
        variation = rng.normal(0.005, 0.039, size)
        for u in (1 / 6, 0.5, 5 / 6):
            axis = unit(d + 2 * u * bend)
            centers = xyz[block] + h * (u * d + u * u * bend)
            width = diameter * (0.57 - 0.21 * u)
            sigma = np.concatenate([width, width, h * (0.20 + 0.04 * u)], axis=1)
            coeff = color.copy()
            coeff[:, 0] += (variation + 0.047 * (u - 0.5)) / DC
            # The degree-two term of 1 - (view dot axis)^2.
            coeff[:, 4:9] -= (8 * np.pi / 15 * 0.058 * u) * basis(axis)[:, 4:9, None]
            opacity = (0.51 - 0.19 * u) * np.sqrt(trust)
            for target, array in zip(
                chunks,
                [centers, coeff, opacity, np.log(sigma), direction_frame(axis)],
                strict=True,
            ):
                target.append(array.astype("f"))
    return tuple(
        np.concatenate([src, *more])
        for src, more in zip((xyz, sh, alpha, logs, rot), chunks, strict=True)
    )


def coverage(xyz, alpha, ids):
    """Estimate nearby solid volume from the agreement of three axis projections.

    Thin membranes and sparse rods occupy very little of a surrounding window.
    Count filled space inside the outer envelope in at least two projections.
    """
    from scipy import ndimage

    span = np.ptp(xyz, axis=0).max()
    cells = np.rint((xyz - xyz.min(0)) * (128 / span)).astype(int) + 8
    grid = np.zeros((145,) * 3, bool)
    grid[tuple(cells[alpha > 0.47].T)] = True
    grid = ndimage.binary_closing(grid, iterations=2) | grid
    votes = np.zeros(grid.shape, "uint8")
    for axis in range(3):
        before = np.maximum.accumulate(grid, axis=axis)
        after = np.flip(np.maximum.accumulate(np.flip(grid, axis), axis=axis), axis)
        votes += before & after
    bulk = ndimage.gaussian_filter((votes >= 2).astype("f"), 4)
    return np.clip((bulk[tuple(cells[ids].T)] - 0.165) / 0.31, 0, 1)
