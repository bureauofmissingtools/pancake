"""Estimate thickness inside a fitted cross section for soft, hollow objects."""

import re

import numpy as np
from harmonics import DC
from scipy import ndimage


def hollow(scene, prompt):
    if not re.search(
        r"\b(cuff|aperture|open end|socket|sleeve|tube|vase|open top)\b",
        prompt,
        re.IGNORECASE,
    ):
        return scene
    p, sh, a, s, q = scene
    # Fit the long axis, then build a local visual hull for each transverse
    # section. A convex hull of the whole object would cut through bent walls.
    xyz = (p - p.mean(0)) @ np.linalg.eigh(np.cov(p.T))[1]
    t = np.rint((xyz[:, 2] - xyz[:, 2].min()) * 200 / np.ptp(xyz[:, 2])).astype(int)
    scale = np.ptp(xyz[:, 2]) / 200
    margin = np.full(len(p), np.inf)
    for theta in np.arange(24) * np.pi / 12:
        projection = xyz[:, :2] @ [np.cos(theta), np.sin(theta)] / scale
        extent = np.full(201, -np.inf)
        good = a > 0.28
        np.maximum.at(extent, t[good], projection[good])
        edge = ndimage.gaussian_filter1d(ndimage.maximum_filter1d(extent, 5), 1.5)
        margin = np.minimum(margin, edge[t] - projection)
    # Only remove deeply buried splats near a concave end. Keep the more
    # convex end and preserve creases along the sides.
    score = [np.sum(a[t < 16]), np.sum(a[t > 184])]
    distance = t if score[0] > score[1] else 200 - t
    width = np.percentile(margin[distance < 35], 95)
    darken = np.clip((margin - 2) / max(width * 0.55, 4), 0, 1) * np.clip(
        (80 - distance) / 30, 0, 1
    )
    rgb = (0.5 + sh[:, 0] * DC).clip(0, 1)
    sh[:, 0] = (rgb * (1 - 0.8 * darken[:, None]) - 0.5) / DC
    keep = (margin < max(width * 0.48, 7)) | (distance > 65)
    return p[keep], sh[keep], a[keep], s[keep], q[keep]
