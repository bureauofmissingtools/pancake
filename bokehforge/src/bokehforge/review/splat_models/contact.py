"""Relax small detached islands onto nearby surfaces in camera coordinates."""

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


def islands(points, alpha, resolution=144):
    span = np.ptp(points, 0).max()
    cells = (
        np.floor((points - points.min(0)) * ((resolution - 5) / span)).astype(int) + 2
    )
    occupied = np.zeros((resolution,) * 3, bool)
    occupied[tuple(cells[alpha > 0.30].T)] = True
    components, _ = ndimage.label(
        ndimage.binary_dilation(occupied), structure=np.ones((3,) * 3, bool)
    )
    labels = components[tuple(cells.T)]
    mass = np.bincount(labels, weights=alpha)
    mass[0] = 0
    return labels, mass


def relax(points, alpha, view, intrinsics, matte):
    """Find contacts with minimal change to the source projection.

    Input points use the camera's normalized world scale. A gap in the observed
    matte disallows contact. Rigidly transport the island, retaining its own
    shape and radiance. Never synthesize a bridge across a visible opening.
    """
    span = np.ptp(points, axis=0).max()
    if span < 1e-6:
        return points, 0
    labels, mass = islands(points, alpha)
    order = np.argsort(-mass)
    if len(order) < 3 or mass[order[1]] < 48:
        return points, 0
    main = order[0]
    ids = np.flatnonzero((labels == main) & (alpha > 0.5))
    if not len(ids):
        return points, 0
    camera = points @ view[:3, :3].T + view[:3, 3]
    # Inverse perspective: XY separation penalizes changes in the source image.
    coordinates = camera.copy()
    coordinates[:, :2] *= 2.8 / camera[:, 2:].clip(0.1)
    tree = cKDTree(coordinates[ids])
    result = points.copy()
    moved = 0
    for label in order[1:]:
        if mass[label] < 48:
            break
        if mass[label] > 0.085 * mass[main]:
            continue
        island = np.flatnonzero(labels == label)
        valid = island[alpha[island] > 0.52]
        if len(valid) < 24:
            continue
        cost, nn = tree.query(coordinates[valid])
        k = cost.argmin()
        src = valid[k]
        dst = ids[nn[k]]
        if cost[k] > 0.135 * span:
            continue
        line = np.linspace(camera[src], camera[dst], 40) @ intrinsics.T
        xy = np.rint(line[:, :2] / line[:, 2:]).astype(int)
        x, y = xy.T
        if (
            x.min() < 0
            or y.min() < 0
            or x.max() >= matte.shape[1]
            or y.max() >= matte.shape[0]
        ):
            continue
        if np.min(matte[y, x]) < 0.45:
            continue
        shift = points[dst] - points[src]
        result[island] += shift
        moved += 1
    return result, moved
