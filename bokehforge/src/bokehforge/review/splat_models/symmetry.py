"""Estimate bilateral structure from the current octree, constrained by the camera."""

import re

import numpy as np
from harmonics import directional_rotation, sampling_directions, unit
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def paired(text):
    """A count alone cannot establish symmetry. It permits testing for it."""
    return bool(
        re.search(
            r"\b(paired|bilateral|opposing|opposite|(?:two|four|six|eight|ten|twelve|[2468]|10|12) [a-z]+s)\b",
            text,
            re.IGNORECASE,
        )
    )


def reflected(x, axis, offset):
    return x - 2 * (x @ axis - offset)[:, None] * axis


def plane(xyz, alpha, camera):
    """Robust nearest-neighbor reflection fit. Return distances in object units."""
    usable = xyz[alpha > 0.5]
    span = np.ptp(xyz, 0).max()
    if len(usable) < 512 or span < 1e-7:
        return None
    origin = np.median(usable, axis=0)
    points = (usable - origin) / span
    tree = cKDTree(points)
    axis0 = unit(np.asarray(camera, dtype=float))
    axes = np.concatenate(
        [np.linalg.eigh(np.cov(points.T))[1].T, sampling_directions(96), axis0[None]]
    )
    axes = axes[np.abs(axes @ axis0) > 0.54]
    sample = points[np.linspace(0, len(points) - 1, 768, dtype=int)]

    def fit(axis, offset, p, width):
        mirrored = reflected(p, axis, offset)
        dist, ids = tree.query(mirrored, distance_upper_bound=width * 4)
        w = 1 / (1 + (dist / width) ** 2)
        return w, ids

    candidates = []
    for n in axes:
        for b in [-0.04, 0.0, 0.04]:
            w, _ = fit(n, b, sample, 0.038)
            candidates.append((w.mean(), n, b))
    best = None
    sample = points[np.linspace(0, len(points) - 1, min(3000, len(points)), dtype=int)]
    for _, n, b in sorted(candidates, key=lambda c: -c[0])[:4]:
        n = n.copy()
        for width in np.geomspace(0.05, 0.012, 14):
            w, idx = fit(n, b, sample, width)
            if w.sum() < 10:
                break
            other = points[idx.clip(max=len(points) - 1)]
            mid = (sample + other) * 0.5
            delta = (sample - other) * 0.5
            w = w / w.sum()
            center = w @ mid
            m = mid - center
            # Minimize the signed distances of pair midpoints to the plane and
            # the lengths of pair displacements parallel to the plane.
            mat = (m.T * w) @ m - (delta.T * w) @ delta
            direction = np.linalg.eigh(mat)[1][:, 0]
            n = direction
            b = n @ center
        w, _ = fit(n, b, sample, 0.018)
        alignment = n @ axis0
        if alignment < 0:
            n, b = -n, -b
        score = w.mean()
        if best is None or score > best[0]:
            best = (
                float(score),
                n,
                float(b * span + n @ origin),
                float(abs(alignment)),
            )
    return best


def complete(xyz, rot, logs, alpha, sh, camera, goal=0, *, lateral_only=False):
    """Reflect a well-supported near side. Enforce proper local quaternion frames."""
    fit = plane(xyz, alpha, camera)
    if fit is None:
        return xyz, rot, logs, alpha, sh, {}
    quality, n, b, alignment = fit
    take = xyz @ n >= b
    fraction = float(alpha[take].sum() / alpha.sum())
    evidence = {
        "quality": quality,
        "alignment": alignment,
        "fraction": fraction,
        "applied": False,
    }
    if lateral_only:
        evidence["vertical_component"] = float(abs(n[2]))
        # Looking down on a flat object can favor a top-to-bottom reflection,
        # removing attachments that only project from the lower face.
        if abs(n[2]) > 0.5:
            return xyz, rot, logs, alpha, sh, evidence
    if quality < 0.51 or alignment < 0.60 or not 0.36 < fraction < 0.64:
        return xyz, rot, logs, alpha, sh, evidence
    if goal:
        from repetition import prune

        retain = prune(xyz, alpha, n, b, goal)
        evidence["pruned"] = int(np.count_nonzero(take & ~retain))
        take &= retain
    reflection = np.eye(3) - 2 * np.outer(n, n)
    matrices = reflection @ Rotation.from_quat(rot[take], scalar_first=True).as_matrix()
    matrices[:, :, 2] *= -1
    q = Rotation.from_matrix(matrices).as_quat(scalar_first=True)
    color = sh[take].copy()
    transform = directional_rotation(reflection, int(np.sqrt(sh.shape[1])) - 1)
    color[:, 1:] = transform @ color[:, 1:]
    evidence["applied"] = True

    def both(src, other=None):
        return np.concatenate(
            (src[take], src[take] if other is None else other.astype(src.dtype))
        )

    return (
        both(xyz, reflected(xyz[take], n, b)),
        both(rot, q),
        both(logs),
        both(alpha),
        both(sh, color),
        evidence,
    )
