"""Fit angular radiance to an occlusion-aware studio using SH3 quadrature."""

import re

import numpy as np
from harmonics import DC, basis, unit
from scipy.spatial import cKDTree


def optics(prompt):
    """Continuous response parameters for the requested material family."""
    metal = bool(
        re.search(
            r"\b(steel|silver|brass|chrome|gold|metal|copper|bronze|aluminum)\b",
            prompt,
            re.IGNORECASE,
        )
    )
    clear = bool(re.search(r"\b(glass|transparent|crystal)\b", prompt, re.IGNORECASE))
    smooth = bool(
        re.search(
            r"\b(glossy|polished|lacquer|porcelain|ceramic|pearly|iridescent|satin)\b",
            prompt,
            re.IGNORECASE,
        )
    )
    return metal, clear, smooth


def field(points, alpha, visibility, directions):
    """Fuse estimated surface normals and the median unobstructed view direction."""
    ids = np.flatnonzero(alpha >= np.quantile(alpha, 0.29))
    support = points[ids]
    tree = cKDTree(support)
    mass = visibility.sum(1)
    moment = (visibility @ directions) / mass[:, None].clip(1e-7)
    normal = np.zeros_like(points)
    openness = np.zeros_like(alpha)
    for start in range(0, len(points), 8192):
        block = slice(start, start + 8192)
        distance, neighbors = tree.query(points[block], k=64, workers=4)
        w = np.exp(-1.45 * (distance / distance[:, -1:].clip(1e-7)) ** 2)
        w /= w.sum(1, keepdims=True)
        x = support[neighbors]
        x -= np.einsum("ij,ijk->ik", w, x)[:, None]
        val, vec = np.linalg.eigh((x.transpose(0, 2, 1) * w[:, None, :]) @ x)
        n = vec[:, :, 0]
        sky = np.einsum("ij,ijk->ik", w, moment[ids[neighbors]])
        n[(sky * n).sum(1) < 0] *= -1
        strength = np.clip(val[:, 0] / val[:, 1].clip(1e-10), 0, 1)
        normal[block] = unit(n + (0.23 + 1.6 * strength[:, None]) * sky)
        openness[block] = np.linalg.norm(sky, axis=1)
    return normal, openness


def panels(normal, views):
    """Two long rectangular emitters plus bounce from a broad overhead source."""
    cosine = normal @ views.T
    front = np.abs(cosine)
    mirror = 2 * cosine[:, :, None] * normal[:, None] - views[None]
    signal = np.zeros_like(front)
    for light, width, height, gain in (
        ((-0.61, -0.48, 0.63), 0.24, 0.61, 1.0),
        ((0.32, 0.83, 0.49), 0.14, 0.73, 0.78),
        ((0.14, 0.22, 0.96), 0.67, 0.63, 0.30),
    ):
        axis = unit(np.array(light, "f"))
        across = unit(np.cross([0.0, 0.0, 1.0], axis)).astype("f")
        vertical = np.cross(axis, across)
        ellipse = (mirror @ across / width) ** 4 + (mirror @ vertical / height) ** 4
        signal += gain * (mirror @ axis).clip(0, 1) * np.exp(-ellipse)
    return signal, front


def quadratic(sh, y, importance):
    """Approximate the cubic lobe on visible directions with damped SH2.

    Remove the weighted mean before fitting, leaving the intercept free.
    A splat with no observations keeps its original first nine terms.
    """
    t = y[:, 1:9]
    residual = sh[:, 9:] @ y[:, 9:].T
    avg = (importance * residual).sum(1, keepdims=True)
    centered = t[None] - (importance @ t)[:, None]
    weighted = (centered * importance[:, :, None]).transpose(0, 2, 1)
    lhs = weighted @ centered + 0.03 * np.eye(8, dtype=sh.dtype)
    rhs = weighted @ (residual - avg)[:, :, None]
    delta = np.linalg.solve(lhs, rhs).squeeze(-1)
    out = sh[:, :9].copy()
    out[:, 1:] += delta
    out[:, 0] += (importance * (residual - delta @ t.T)).sum(1) / DC
    return out


def project(normals, openness, rgb, views, weights, prompt, degree=3):
    """Fit a view-dependent correction without changing mean pigment exposure."""
    metal, clear, smooth = optics(prompt)
    strength = 0.38 if metal or clear else 0.21 if smooth else 0.095
    reflected, front = panels(normals, views)
    importance = weights / (weights.sum(1, keepdims=True).clip(1e-7))
    confidence = np.clip(openness / 0.48, 0.25, 1)
    fresnel = (1 - front) ** 4
    # Bound the low-order expansion. Some projection error is preferable to
    # high-amplitude dark bands adjacent to sharp lights.
    response = reflected * (0.75 + 0.25 * front) + 0.50 * fresnel
    response *= strength * confidence[:, None]
    response -= np.sum(importance * response, axis=1, keepdims=True)
    y = basis(-views).astype("f")
    window = np.repeat([1.0, 0.98, 0.9, 0.74], [1, 3, 5, 7])
    sh = (response @ y) * ((4 * np.pi / len(views)) * window.astype("f"))
    # Restore the exposure constraint after band limitation.
    sh[:, 0] -= np.sum((sh @ y.T) * importance, 1) / DC
    if degree == 2:
        sh = quadratic(sh, y, importance)
    tint = np.ones_like(rgb)
    if metal:
        tint = 0.61 + 0.39 * rgb
    return sh[:, :, None] * tint[:, None, :]


def illuminate(
    xyz,
    rot,
    logs,
    alpha,
    sh,
    prompt,
    count,
    degree=3,
    *,
    occlusion=None,
):
    from transport import exposure

    weights, views = exposure(xyz, rot, np.exp(logs), alpha, count)
    normal, openness = field(xyz, alpha, weights, views)
    out = np.zeros((len(xyz), (degree + 1) ** 2, 3), "f")
    out[:, 0] = sh[:, 0]
    out[:, 1:9] = 0.29 * sh[:, 1:]
    rgb = (sh[:, 0] * DC + 0.5).clip(0, 1)
    for start in range(0, len(xyz), 4096):
        b = slice(start, start + 4096)
        response = project(
            normal[b], openness[b], rgb[b], views, weights[b], prompt, degree
        )
        out[b] += response
    if occlusion is not None:
        from bounce import shade

        metal, clear, smooth = optics(prompt)
        occlusion["hemisphere_flux"] = shade(
            xyz,
            alpha,
            normal,
            out,
            degree,
            rays=occlusion["studio_cones"],
            strength=0.23 if clear else 0.62 if metal or smooth else 0.85,
        )
    return out
