"""Stackroom's multiview optics generator. Blender requests may share loaded weights."""

import json
import sys
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from harmonics import estimate_radiance, unit
from PIL import Image
from ply_writer import write_gaussians
from publication import publish
from runtime import (
    TRIPO_MODULES,
    TRIPO_SOURCE_REVISION,
    VIEW_COUNT,
    WEIGHTS,
    load_cached_extension,
    sha256,
    stage,
)

SETTINGS = {
    "shape_steps": 32,
    "shape_guidance": 4.6,
    "shape_shift": 3.0,
    "gaussians": 262144,
    "part_views": 16,
    "bundle_steps": 168,
    "guard_views": 12,
    "edited_views": VIEW_COUNT,
    "edited_steps": 450,
    "subdivision_budget": 1030000,
    "fiber_budget": 120000,
    "patch_grid": 96,
    "normal_views": VIEW_COUNT,
    "normal_steps": 4,
}


# Apply these after loading the scaffold so interrupted jobs also get the
# current appearance pass without changing their recorded shape parameters.
OPTICS_SETTINGS = {
    "visibility_views": 96,
    "detail_per_view": 235000,
    "extinction_views": 24,
    "clear_extinction": 0.48,
    "studio_cones": 96,
}


def load(code, weights):
    for name, expected in TRIPO_MODULES.items():
        if sha256(code / name) != expected:
            raise ValueError(f"TripoSplat code digest mismatch for {name}")
    sys.path.insert(0, str(code))
    from triposplat import TripoSplatPipeline

    return TripoSplatPipeline(
        str(weights / "diffusion_models/triposplat_fp16.safetensors"),
        str(weights / "vae/triposplat_vae_decoder_fp16.safetensors"),
        str(weights / "clip_vision/dino_v3_vit_h.safetensors"),
        str(weights / "vae/flux2-vae.safetensors"),
        str(weights / "background_removal/birefnet.safetensors"),
    )


@torch.no_grad()
def decode(pipe, image, seed, settings):
    gen = torch.Generator(device="cuda").manual_seed(seed)
    prepared = pipe.preprocess_image(image, erode_radius=0)
    guidance = settings["shape_guidance"]

    def report(step, total):
        stage(f"Inferring 3D structure ({step}/{total})")

    latent = pipe.sample_latent(
        pipe.encode_image(prepared, generator=gen),
        steps=settings["shape_steps"],
        guidance_scale=guidance,
        callback=report,
        shift=settings["shape_shift"],
        generator=gen,
    )
    camera = unit(latent["camera"][0, 0, :3].float().cpu().numpy())
    torch.manual_seed(seed)
    splats = pipe.decode_latent(latent["latent"], num_gaussians=settings["gaussians"])
    xyz, _, dc, a, logs, rot = splats._get_ply_data(
        transform=np.eye(3, dtype=np.float32)
    )
    alpha = 1 / (1 + np.exp(-np.clip(a[:, 0].astype("f"), -16, 16)))
    valid = (
        np.isfinite(np.column_stack([xyz, dc, alpha, logs, rot])).all(1)
        & (alpha > 0.004)
        & (np.linalg.norm(rot, axis=1) > 0.0001)
    )
    xyz, dc, alpha, logs, rot = [
        v[valid].astype("f") for v in (xyz, dc, alpha, logs, rot)
    ]
    return xyz, dc, alpha, logs, unit(rot), camera, np.array(prepared)


def shape(folder, job, pipe=None):
    from bundle import optimize
    from correspondence import integrate
    from framing import pairs
    from lens import guide
    from symmetry import complete, paired

    start = monotonic()
    if pipe is None:
        stage("Loading TripoSplat")
        paths = job["model_paths"]
        pipe = load(Path(paths["code"]), Path(paths["weights"]))
    settings = SETTINGS.copy()
    with Image.open(folder / "studio.png") as image:
        xyz, dc, alpha, logs, rot, camera, pixels = decode(
            pipe, image, job["seed"], settings
        )
    sh = estimate_radiance(xyz, dc, alpha, camera * 2)
    pixels[pixels.max(2) <= 4] = 120
    stage("Refining camera, geometry, optical depth and pigment")
    xyz, logs, alpha, sh, stats = optimize(
        xyz,
        rot,
        logs,
        alpha,
        sh,
        pixels,
        steps=settings["bundle_steps"],
        views=settings["guard_views"],
    )
    settings["bundle"] = stats
    if stats and paired(job["prompt"]):
        stage("Fitting a bilateral plane to repeated structures")
        xyz, rot, logs, alpha, sh, settings["bilateral"] = complete(
            xyz,
            rot,
            logs,
            alpha,
            sh,
            np.array(stats["back"]),
            lateral_only=True,
            goal=pairs(job["prompt"]),
        )
    stage("Matching material regions across sixteen views")
    sh[:, 0], settings["mean_part_correction"] = integrate(
        pipe.dinov3,
        xyz,
        rot,
        logs,
        alpha,
        sh,
        pixels,
        views=settings["part_views"],
    )
    if job.get("asset_type") == "blender":
        stage("Saving surface samples and pigment")
        np.savez(folder / "scaffold.npz", xyz=xyz, logs=logs, alpha=alpha, dc=sh[:, 0])
        return
    stage("Rendering eight pose guides")
    guide(folder, xyz, rot, logs, alpha, sh, axial=True, broad=True)
    np.savez(
        folder / "scaffold.npz",
        xyz=xyz,
        rot=rot,
        logs=logs,
        alpha=alpha,
        sh=sh,
        settings=json.dumps(settings),
        elapsed=monotonic() - start,
    )


def write_metric(path, scene, extent):
    """The fitted field is already Z-up. Preserve every sample and SH band."""
    xyz, sh, alpha, logs, rot = scene
    if not 512 <= len(xyz) <= 10_000_000 or not all(
        np.isfinite(v).all() for v in scene
    ):
        raise ValueError("Invalid Gaussian count or nonfinite field")
    if sh.shape[1] not in (16, 25) or not np.any(sh[:, 4:9]):
        raise ValueError("Expected fitted third- or fourth-order directional color")
    span = np.ptp(xyz, axis=0)
    if span.max() <= 1e-8:
        raise ValueError("The fitted subject has no measurable extent")
    scale = extent / span.max()
    origin = (xyz.max(0) + xyz.min(0)) / 2
    origin[2] = xyz[:, 2].min()
    alpha = alpha.clip(1e-6, 1 - 1e-6)
    write_gaussians(
        path,
        (xyz - origin) * scale,
        sh[:, 0],
        sh[:, 1:],
        np.log(alpha / (1 - alpha)),
        logs + np.log(scale),
        rot,
        comment="Z-up metric 3D Gaussian splat",
    )
    return span * scale, {
        "source_gaussians": len(xyz),
        "kept_gaussians": len(xyz),
        "sh_degree": 4 if sh.shape[1] == 25 else 3,
        "source_to_metres": float(scale),
        "bound_extent_m": float((span * scale).max()),
    }


def finish(folder, job, settings, scene, area, n):
    from filaments import grow
    from surface_fusion import fuse

    field = fuse(
        folder, scene, area, n, job["prompt"], job["seed"], settings["detail_per_view"]
    )
    field = grow(*field, job, budget=settings["fiber_budget"])
    stage("Writing the metric Gaussian PLY")
    return write_metric(folder / "source.ply", field, job["extent_m"])


def fit(folder, job):
    from extinction import solve
    from lens import fit as fit_surface
    from material import relight
    from studio import optics
    from volume import hollow

    start = monotonic()
    load_cached_extension()
    stage("Registering eight additional views")
    with np.load(folder / "scaffold.npz", allow_pickle=False) as data:
        xyz, rot, logs, alpha, sh = (
            data[k] for k in ("xyz", "rot", "logs", "alpha", "sh")
        )
        settings = {**json.loads(str(data["settings"])), **OPTICS_SETTINGS}
        elapsed = float(data["elapsed"])
    xyz, rot, logs, alpha, sh, settings["study_weights"] = fit_surface(
        folder,
        xyz,
        rot,
        logs,
        alpha,
        sh,
        settings["subdivision_budget"],
        settings["edited_steps"],
        patches=settings,
        geometry=(job["model_paths"]["normals"], job["seed"]),
    )
    settings["edit_digests"] = [
        sha256(folder / f"edit-{i}.png") for i in range(VIEW_COUNT)
    ]
    stage("Estimating cavity structure and optical depth")
    xyz, sh, alpha, logs, rot = hollow((xyz, sh, alpha, logs, rot), job["prompt"])
    alpha, settings["transmission"] = solve(
        xyz,
        rot,
        logs,
        alpha,
        sh[:, 0],
        job["prompt"],
        views=settings["extinction_views"],
    )
    if optics(job["prompt"])[1]:
        alpha = 1 - np.power(1 - alpha.clip(0, 0.99999), settings["clear_extinction"])
    stage("Estimating surface visibility and pigment")
    sh, area, n = relight(xyz, sh, alpha, logs, rot, job["prompt"], settings)
    span, calibration = finish(
        folder, job, settings, (xyz, sh, alpha, logs, rot), area, n
    )
    settings["export_degree"] = calibration["sh_degree"]
    api = job["image_api"]
    settings.update(
        image_model=api["model"], image_size=api["actual_size"], image_api=api
    )
    receipt = {
        "prompt": job["prompt"],
        "image_prompt": job["image_prompt"],
        "seed": job["seed"],
        "method": "multiview-optics-22",
        "up": "z",
        "source_photo_sha256": sha256(folder / "studio.png"),
        "anchor_used": bool(settings["bundle"]),
        "settings": settings,
        "weights": WEIGHTS,
        "source_revision": TRIPO_SOURCE_REVISION,
        "reconstruction_seconds": elapsed + monotonic() - start,
    }
    publish(
        folder,
        job,
        receipt,
        span,
        calibration,
        {"foreground": "all", "max_gaussians": 10_000_000, "max_sh_degree": 4},
    )


def serve():
    """The caller owns one GPU slot. Any failure discards the entire process."""
    import random

    pipe = paths = None
    for line in sys.stdin:
        request = Path(json.loads(line))
        job = json.loads(request.read_text(encoding="utf-8"))["job"]
        if job.get("asset_type") != "blender":
            raise ValueError("The persistent worker only handles Blender reconstruction")
        if paths != job["model_paths"]:
            if pipe is not None:
                raise ValueError("Model paths changed during reconstruction")
            paths = job["model_paths"]
            stage("Loading TripoSplat")
            pipe = load(Path(paths["code"]), Path(paths["weights"]))
        # Reset all generators, even those used implicitly by geometry helpers.
        seed = job["seed"]
        random.seed(seed)
        np.random.seed(seed % 2**32)
        torch.manual_seed(seed)
        shape(request.parent, job, pipe)
        torch.cuda.empty_cache()
        print("STACKROOM_SHAPE_DONE", flush=True)


def main(request, mode):
    job = json.loads(request.read_text(encoding="utf-8"))["job"]
    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA is unavailable in the configured model Python environment"
        )
    {"shape": shape, "fit": fit}[mode](request.parent, job)


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve-blender"]:
        serve()
    else:
        main(Path(sys.argv[1]), sys.argv[2])
