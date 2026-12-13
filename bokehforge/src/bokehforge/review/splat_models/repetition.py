"""Count repeated supports using the persistence of isolated branches in 3D."""

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


def prune(points, alpha, axis, offset, goal):
    """Remove a surplus repeated extremity only with agreement across slices.

    Work on one side of an inferred bilateral object before reflection. Look
    for a row of long projections that reach a common support plane. A row
    must have one extra member and a unique spacing and volume outlier.
    """
    keep = np.ones(len(points), bool)
    span = np.ptp(points, 0).max()
    if goal < 2 or span < 1e-7 or abs(axis[2]) > 0.48:
        return keep
    up = np.array([0.0, 0.0, 1.0]) - axis * axis[2]
    up /= np.linalg.norm(up)
    along = np.cross(up, axis)
    centers = points @ np.stack((axis, along, up), 1)
    centers -= np.array(
        [offset, np.median(centers[:, 1]), np.quantile(centers[:, 2], 0.003)]
    )
    centers /= span
    valid = (alpha > 0.46) & (centers[:, 0] > 0)
    cloud = centers[valid]
    if len(cloud) < 512:
        return keep
    res = 118
    cells = np.rint((cloud - cloud.min(0)) * res).astype(int) + 2
    shape = tuple(cells.max(0) + 3)
    votes = []
    for level in np.arange(0.065, 0.29, 0.022):
        subset = cloud[:, 2] < level
        grid = np.zeros(shape, bool)
        grid[tuple(cells[subset].T)] = True
        regions, _ = ndimage.label(
            ndimage.binary_dilation(grid), np.ones((3, 3, 3), bool)
        )
        groups = regions[tuple(cells.T)]
        count = np.bincount(groups)
        parts = []
        for tag in np.flatnonzero(count > len(cloud) * 0.003):
            if tag == 0:
                continue
            group = cloud[groups == tag]
            if np.quantile(group[:, 2], 0.08) > 0.048 or np.median(group[:, 0]) < 0.065:
                continue
            parts.append((np.mean(group[:, 1]), np.mean(group[:, 0]), len(group), tag))
        if len(parts) != goal + 1:
            continue
        data = np.array(sorted(parts))
        if np.ptp(data[:, 1]) > 0.38 or data[:, 2].min() < 0.19 * data[:, 2].max():
            continue

        def cost(i, data=data):
            row = np.delete(data, i, axis=0)
            gap = np.diff(row[:, 0])
            return (
                np.std(np.log(row[:, 2]))
                + 0.8 * np.std(gap) / gap.mean().clip(0.01)
                + 1.3 * np.std(row[:, 1])
            )

        errors = np.array([cost(i) for i in range(len(data))])
        first, second = np.argsort(errors)[:2]
        if errors[first] > 0.46 or errors[second] - errors[first] < 0.09:
            continue
        # Require less geometric evidence for the outlier than a typical member.
        if data[first, 2] > 0.88 * np.median(data[:, 2]):
            continue
        votes.append((first, groups == data[first, 3], level))
    if len(votes) < 3 or len({v[0] for v in votes}) > 1:
        return keep
    _, branch, level = votes[-1]
    # Collect the lower-opacity samples belonging to the same projection.
    ids = np.flatnonzero((centers[:, 0] > 0) & (centers[:, 2] < level + 0.015))
    _, near = cKDTree(cloud).query(centers[ids])
    keep[ids[branch[near]]] = False
    return keep
