"""Infer pigment and bake a fixed studio into visibility-conditioned angular RGB."""

import re

import numpy as np
from harmonics import DC, fourth_order_basis, unit
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree
from studio import field, optics
from transport import exposure


def filter_normals(p, n, a):
    # Average in object space rather than camera space. An opposed surface
    # must retain its own normal even where two sheets share a voxel.
    xy = (p - p.min(0)) * (97 / np.ptp(p, axis=0).max()) + 3
    idx = tuple(xy.round().astype(int).T)
    field = np.zeros((104, 104, 104, 3), "f")
    np.add.at(field, idx, n * a[:, None])
    smooth = unit(gaussian_filter(field, (1.25, 1.25, 1.25, 0))[idx])
    agreement = (n * smooth).sum(1, keepdims=True).clip(0, 1)
    return unit(n + 0.95 * agreement * smooth)


def interference(rgb, cosine):
    # Approximate a multilayer peak with the dominant pigment wavelength
    # and a refracted angle inside a dielectric coating.
    wave = np.array([630, 535, 460], "f")
    weights = rgb**4
    peak = (weights @ wave) / weights.sum(1).clip(1e-7)
    internal = np.sqrt(1 - (1 - cosine**2) / 1.61**2)
    shift = peak[:, None] * internal
    color = np.exp(-0.5 * ((shift[:, :, None] - wave) / 55) ** 2)
    return 0.45 * color * np.ptp(rgb, axis=1)[:, None, None]


def pigment(p, rgb, a):
    # Recover color under clipped highlights from nearby supported samples.
    tree = cKDTree(p)
    average = np.empty_like(rgb)
    variance = np.empty(len(p), "f")
    for start in range(0, len(p), 8192):
        b = slice(start, start + 8192)
        d, i = tree.query(p[b], k=32, workers=4)
        w = a[i] * np.exp(-((d / d[:, -1:].clip(1e-7)) ** 2))
        w /= w.sum(1, keepdims=True).clip(1e-7)
        average[b] = np.einsum("ij,ijk->ik", w, rgb[i])
        variance[b] = np.sqrt(
            np.sum(w * (rgb[i].mean(2) - average[b].mean(1)[:, None]) ** 2, 1)
        )
    return average, variance


def response(
    n,
    rgb,
    rough,
    strength,
    views,
    vis,
    metallic,
    film,
    transmitted=None,
    *,
    design,
):
    # Solve in the visible hemisphere, with a small global prior for unseen angles.
    cosine = n @ views.T
    mirror = 2 * cosine[:, :, None] * n[:, None] - views
    light = np.zeros_like(cosine)
    for axis, width, height, power in [
        ((-0.6, -0.5, 0.64), 0.31, 0.82, 1.0),
        ((0.38, 0.81, 0.45), 0.22, 0.68, 0.82),
        ((0.14, 0.25, 0.95), 0.72, 0.58, 0.51),
        ((0.2, -0.83, -0.45), 0.38, 0.7, 0.48),
    ]:
        z = unit(np.array(axis, "f"))
        x = unit(np.cross(np.array([0, 0, 1], "f"), z))
        y = np.cross(z, x)
        blur = rough[:, None] ** 2
        radius = (mirror @ x) ** 2 / (width**2 + blur) + (mirror @ y) ** 2 / (
            height**2 + blur
        )
        light += power * np.exp(-radius) * (mirror @ z).clip(0, 1) / (1 + 2 * blur)
    grazing = (1 - np.abs(cosine)).clip(0, 1)
    fresnel = grazing**4
    tint = (0.28 + 0.72 * rgb) if metallic else np.ones_like(rgb)
    signal = (
        light[:, :, None] * tint[:, None] + 0.48 * fresnel[:, :, None]
    ) * strength[:, None, None]
    if transmitted is not None:
        signal += 0.78 * transmitted[:, :, None] * (0.55 + 0.45 * rgb[:, None])
    # A broad reflected sky and dark flags retain energy at low orders.
    sky = 0.20 * mirror[..., 2] - 0.15 * mirror[..., 0] + 0.12 * mirror[..., 1]
    signal += sky[:, :, None] * strength[:, None, None] * tint[:, None]
    if film:
        signal += interference(rgb, cosine)
    if transmitted is not None:
        signal += 0.63 * transmitted[:, :, None]
    w = vis / vis.sum(1, keepdims=True).clip(1e-8)
    signal -= np.einsum("ij,ijk->ik", w, signal)[:, None]
    y = design
    weighted = y.T[None] * (w[:, None] + 0.09 / len(views))
    penalty = np.diag(
        np.repeat([0.001, 0.003, 0.006, 0.009, 0.013], [1, 3, 5, 7, 9])
    ).astype("f")
    fit = np.linalg.solve(weighted @ y + penalty, weighted @ signal)
    fit[:, 0] -= np.einsum("ij,ijk->ik", w @ y, fit) / DC
    return fit


def relight(p, sh, a, s, q, prompt, settings):
    from bounce import shade
    from runtime import stage

    vis, views = exposure(p, q, np.exp(s), a, settings["visibility_views"])
    n, openness = field(p, a, vis, views)
    n = filter_normals(p, n, a)
    rgb = (0.5 + DC * sh[:, 0]).clip(0, 1)
    base, contrast = pigment(p, rgb, a)
    metal, clear, smooth = optics(prompt)
    film = bool(
        re.search(r"\b(iridescent|opalescent|lustrous)\b", prompt, re.IGNORECASE)
    )
    gloss = 0.85 if metal or clear or film else 0.58 if smooth else 0.13
    rough = np.clip(0.64 - 0.57 * gloss + 0.7 * contrast, 0.1, 0.74)
    strength = gloss * np.clip(openness * 2.6, 0.3, 1) * (0.55 + 0.45 * base.max(1))
    highlight = ((rgb.min(1) - base.min(1)) / 0.24).clip(0, 1) * gloss
    color = rgb + (0.22 - 0.97 * highlight[:, None]) * (rgb - base)
    color = np.clip(0.025 + 0.95 * color, 0, 1)
    # Avoid painting a permanent white environment on smooth surfaces.
    # Reduce broad brightness extrema, retaining the local pigment ratio.
    lum = base.mean(1)
    center = np.median(lum[a > 0.25]) if (a > 0.25).any() else np.median(lum)
    compression = 0.55 if metal or film else 0.27 if smooth else 0.12
    delta = compression * (center - lum)
    color += delta[:, None] * base / (lum[:, None] + 0.10)
    color = color.clip(0.012, 0.985)
    rough = np.maximum(0.13, rough * 0.78)
    strength *= 1.55 if metal or film or smooth else 1.2
    # Strengthen angular signal at occluded surface points with reliable pigment.
    strength += 0.12 * gloss
    # Reduce white speckles and synthetic glitter over matte colored surfaces.
    chroma = color - color.mean(1, keepdims=True)
    local = base - base.mean(1, keepdims=True)
    color = (color + 0.42 * (local - chroma)).clip(0.01, 0.99)
    if gloss < 0.2:
        strength *= 0.48
    if clear:
        strength *= 1.13
    if gloss > 0.5:
        # Remove the white component of bright baked marks, preserving
        # high frequency chromatic contrast and most shadow detail.
        color -= (0.50 * np.maximum(0, color.min(1) - 0.56))[:, None]
        color = 0.78 * color + 0.22 * base
        strength = np.minimum(1.18, strength)
    elif not re.search(r"\b(fuzzy|wool|fur|dry|matte)\b", prompt, re.IGNORECASE):
        strength += 0.18
    if clear:
        from glass import trace

        stage("Tracing refraction through the fitted volume")
        light, cells = trace(p, n, a, views)
    stage("Fitting fourth-order directional color")
    design = fourth_order_basis(-views).astype("f")
    out = np.empty((len(p), design.shape[1], 3), "f")
    for start in range(0, len(p), 2048):
        b = slice(start, start + 2048)
        out[b] = response(
            n[b],
            base[b],
            rough[b],
            strength[b],
            views,
            vis[b],
            metal,
            film,
            light[cells[b]] if clear else None,
            design=design,
        )
    out[:, 0] += (color - 0.5) / DC
    # Diffuse occlusion has a cubic angular response. Keep the fourth band intact.
    stage("Integrating diffuse occlusion")
    shade(
        p, a, n, out[:, :16], 3, rays=settings["studio_cones"],
        strength=0.28 if clear else 0.85,
    )
    return out, vis.mean(1), n
