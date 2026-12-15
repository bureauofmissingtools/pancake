"""Reconstruct an editable surface from TripoSplat's fitted samples."""

import os
from pathlib import Path
import re
import subprocess

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .harmonics import DC
from .runtime import TRIPO_REPO, TRIPO_REVISION, TRIPO_SOURCE_REVISION, atomic_json, sha256, stage


GRID = 256


def material(prompt):
    """Treat material words as priors for a single dominant surface."""
    def mentions(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", prompt, re.I))

    transparent = mentions("glass|transparent|quartz|crystal|crystals|translucent|refractive")
    metal = not transparent and mentions(
        "metal|metallic|steel|silver|brass|chrome|gold|copper|bronze|aluminum|aluminium|titanium"
    )
    film = mentions("iridescent|opalescent|pearlescent|dichroic")
    glossy = mentions("glossy|polished|lacquered|glazed|satin|waxy|shiny|wet") or film
    rough = mentions("matte|rough|brushed|frosted|weathered|tarnished")
    if transparent:
        roughness = .29 if rough else .065
    elif metal or glossy:
        roughness = .38 if rough else .21
    else:
        roughness = .64 if rough else .49
    return dict(metallic=float(metal), transmission=.94 if transparent else 0.,
                coat=.32 if glossy and not metal else 0., roughness=roughness,
                film_nm=355 if film else 0, sheen=.28 if mentions("fuzzy|wool|velvet|fur|fabric") else 0.)


def density(points, opacity, sigma, resolution):
    """Scatter optical mass, accounting for each observation's projected area."""
    pad = 7
    step = np.ptp(points, axis=0).max() / resolution
    origin = points.min(0) - pad * step
    grid = (points - origin) / step
    volume = np.zeros(tuple(np.ceil(grid.max(0)).astype(int) + pad), np.float32)
    base = np.floor(grid).astype(int)
    frac = grid - base
    area = np.prod(np.sort(sigma / step, axis=1)[:, 1:], axis=1)
    mass = -np.log1p(-np.clip(opacity, 0, .99)) * np.clip(area, .18, 5)
    for corner in np.ndindex(2, 2, 2):
        weight = np.where(corner, frac, 1 - frac).prod(1)
        np.add.at(volume, tuple((base + corner).T), mass * weight)

    field = ndimage.gaussian_filter(volume, 1.18)
    level = np.median(field[tuple(base[opacity >= np.median(opacity)].T)]) * .075
    if not np.isfinite(level) or level <= 0:
        raise ValueError("The reconstruction has no measurable surface.")
    # Reject detached dust, retaining substantial disconnected components.
    mask = field >= level
    labels, _ = ndimage.label(mask)
    sizes = np.bincount(labels.ravel())
    keep = sizes >= max(48, sizes[1:].max(initial=0) * .0006)
    keep[0] = False
    mask = keep[labels]
    if not mask.any():
        raise ValueError("The reconstruction has no supported components.")
    # Seal narrow cracks and enclosed interiors while preserving through-holes.
    # Fill before erosion so a few pinholes cannot expose the entire
    # back of a thin, otherwise closed shell.
    expanded = ndimage.binary_dilation(mask, iterations=5)
    inside = ndimage.binary_erosion(ndimage.binary_fill_holes(expanded), iterations=5)
    field = np.clip(field / level - 1, -.95, .95)
    field[inside] = np.maximum(field[inside], .2)
    field[~inside] = np.minimum(field[~inside], -.2)
    return ndimage.gaussian_filter(field, 1.08), origin, step


def surface_nets(field):
    """One vertex per straddling cell, one oriented quad per sign-changing edge.

    The field has a negative border. Average the interpolated edge crossings
    in each cell to avoid quantizing surface positions to voxel centers.
    """
    positive = field > 0
    strides = np.array([field.shape[1] * field.shape[2], field.shape[2], 1])
    quads, cuts = [], []
    for axis in range(3):
        indices = np.nonzero(np.diff(positive, axis=axis))
        start = np.column_stack(indices)
        offset = start @ strides
        left = field[indices]
        right = field.ravel()[offset + strides[axis]]
        cut = start.astype(np.float32)
        cut[:, axis] += left / (left - right)
        u, v = strides[(axis + 1) % 3], strides[(axis + 2) % 3]
        face = offset[:, None] - [0, u, u + v, v]
        face[left < 0] = face[left < 0, ::-1]
        quads.append(face)
        cuts.append(cut)
    faces = np.concatenate(quads)
    if not len(faces):
        raise ValueError("The reconstructed surface is empty.")
    _, index, counts = np.unique(faces.ravel(), return_inverse=True, return_counts=True)
    intersections = np.concatenate(cuts)
    positions = np.column_stack([
        np.bincount(index, weights=np.repeat(axis, 4)) / counts for axis in intersections.T
    ])
    # Relax short wavelength bumps without shrinking the whole silhouette.
    faces = index.reshape(-1, 4)
    neighbor = np.roll(faces, 1, axis=1).ravel()
    for weight in (.52, -.48) * 4:
        smooth = np.column_stack([
            np.bincount(index, weights=axis[neighbor]) / counts for axis in positions.T
        ])
        positions += weight * (smooth - positions)
    return positions, faces.astype(np.int32)


def pigments(vertices, points, colors, alpha, step, profile):
    """Transfer nearby pigment, attenuating clipped white glints and broad shading."""
    tree = cKDTree(points)
    rgb = np.empty_like(vertices, dtype=np.float32)
    roughness = np.empty(len(vertices), np.float32)
    gloss = 1 - profile["roughness"]
    for start in range(0, len(vertices), 16384):
        part = slice(start, start + 16384)
        distance, ids = tree.query(vertices[part], k=24, workers=4)
        # A narrow kernel keeps markings. A second, wider neighborhood
        # estimates the brightest deviations from local pigment.
        samples = colors[ids]
        weights = alpha[ids] / (distance**2 + (.65 * step)**2)
        base = np.einsum("ij,ijk->ik", weights / weights.sum(1, keepdims=True), samples)
        bright = (samples.min(2) - base.min(1)[:, None]).clip(0, .3) / .3
        weights *= (1 - gloss * bright) / (distance**2 + (.65 * step)**2)
        tint = np.einsum("ij,ijk->ik", weights / weights.sum(1, keepdims=True), samples)
        roughness[part] = profile["roughness"] + .32 * samples.mean(2).std(1)
        rgb[part] = tint
    # Estimate local color under neutral light. A white specular patch on a
    # saturated surface should inherit some chroma from its surroundings.
    if not profile["transmission"] and len(vertices) >= 24:
        neutral = rgb.min(1, keepdims=True)
        saturation = rgb.max(1, keepdims=True) - neutral
        samples = rgb[::12].copy()
        coarse = cKDTree(vertices[::12])
        for start in range(0, len(vertices), 16384):
            part = slice(start, start + 16384)
            _, ids = coarse.query(vertices[part], k=min(48, len(coarse.data)), workers=4)
            neighborhood = samples[ids]
            weights = .1 + saturation[::12][ids]
            diffuse = (neighborhood * weights).sum(1) / weights.sum(1)
            glare = np.clip((neutral[part] - diffuse.min(1, keepdims=True)) * 2, 0, .84)
            rgb[part] += gloss * glare * (diffuse - rgb[part])
    lum = rgb.mean(1, keepdims=True)
    rgb += (.45 * gloss * (np.median(lum) - lum)) * rgb / (lum + .09)
    if profile["transmission"]:
        rgb = .82 + .18 * rgb
    rgb = np.clip(rgb, .01, 1)
    linear = np.where(rgb < .04045, rgb / 12.92, ((rgb + .055) / 1.055)**2.4)
    return linear, roughness.clip(.045, .88)


def reconstruct(data, extent, profile, resolution=GRID):
    xyz, alpha, logs, dc = (data[key] for key in ("xyz", "alpha", "logs", "dc"))
    usable = np.isfinite(np.column_stack([xyz, alpha, logs, dc])).all(1) & (alpha > .025)
    if usable.sum() < 64:
        raise ValueError("Too few supported 3D samples for Blender.")
    low, high = np.quantile(xyz[usable], [.003, .997], axis=0)
    span = (high - low).max()
    if span <= 1e-8:
        raise ValueError("The reconstructed object has no measurable extent.")
    usable &= ((xyz >= low - .12 * span) & (xyz <= high + .12 * span)).all(1)
    points = xyz[usable]
    if len(points) < 24:
        raise ValueError("Too few foreground samples for Blender.")
    colors = (.5 + DC * dc[usable]).clip(0, 1)
    field, origin, step = density(points, alpha[usable], np.exp(logs[usable].clip(-24, 4)), resolution)
    coords, faces = surface_nets(field)
    vertices = origin + step * coords
    rgb, roughness = pigments(vertices, points, colors, alpha[usable], step, profile)
    # TripoSplat's native axes are Z up. Put the object's base on the XY plane.
    vertices -= (vertices.min(0) + vertices.max(0)) / 2
    vertices[:, 2] -= vertices[:, 2].min()
    vertices *= extent / np.ptp(vertices, axis=0).max()
    return dict(vertices=vertices.astype(np.float32), faces=faces, rgb=rgb, roughness=roughness)


def generate(folder, job, executable):
    profile = material(job["prompt"])
    stage("Reconstructing the mesh and transferring surface colors")
    with np.load(folder / "scaffold.npz") as data:
        mesh = reconstruct(data, job["extent_m"], profile)
    path = folder / "mesh.npz"
    np.savez(path, **mesh)
    receipt = dict(prompt=job["prompt"], label=" ".join(job["prompt"].split())[:140],
                   image_prompt=job["image_prompt"], image_api=job["image_api"],
                   source_photo_sha256=sha256(folder / "studio.png"), seed=job["seed"],
                   model="Text-to-Blender", method="surface-nets-v1", up="z", extent_m=job["extent_m"],
                   weights={TRIPO_REPO: TRIPO_REVISION}, source_revision=TRIPO_SOURCE_REVISION,
                   material=profile, resolution=GRID, vertices=len(mesh["vertices"]), quads=len(mesh["faces"]))
    atomic_json(folder / "generation.json", receipt)
    stage("Creating the Blender object and Cycles material")
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}
    subprocess.run([executable, "--background", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "1", "--python", str(Path(__file__).with_name("blend_scene.py")),
                    "--", str(folder)], check=True, env=env)
    receipt["blend_sha256"] = sha256(folder / "source.blend")
    atomic_json(folder / "generation.json", receipt)
    path.unlink()
