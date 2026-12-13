"""Stackroom's Chisel generator. Each stage runs in a fresh CUDA process."""

import json
import sys
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from harmonics import estimate_radiance, unit
from PIL import Image
from ply_writer import write_gaussians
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
    "visibility_views": 64,
    "subdivision_budget": 1030000,
    "fiber_budget": 120000,
    "motion_grid": 52,
    "export_degree": 3,
    "extinction_views": 24,
    "color_bins": 36,
    "glass_strength": 0.42,
    "patch_grid": 96,
    "studio_cones": 128,
    "normal_views": VIEW_COUNT,
    "normal_steps": 4,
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


def shape(folder, job):
    from bundle import optimize
    from correspondence import integrate
    from framing import pairs
    from lens import guide
    from symmetry import complete, paired

    start = monotonic()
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


def fit(folder, job):
    from filaments import grow
    from lens import fit as fit_surface
    from studio import illuminate, optics

    start = monotonic()
    load_cached_extension()
    stage("Registering eight additional views")
    with np.load(folder / "scaffold.npz", allow_pickle=False) as data:
        xyz, rot, logs, alpha, sh = (
            data[k] for k in ("xyz", "rot", "logs", "alpha", "sh")
        )
        settings = json.loads(str(data["settings"]))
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
    if optics(job["prompt"])[1]:
        from transmission import fit as transmit

        alpha, settings["transmission"] = transmit(
            xyz,
            rot,
            logs,
            alpha,
            sh[:, 0],
            job["prompt"],
            glass_strength=settings["glass_strength"],
        )
    else:
        from extinction import solve

        stage("Estimating optical depth along overlapping paths")
        alpha, settings["transmission"] = solve(
            xyz,
            rot,
            logs,
            alpha,
            sh[:, 0],
            job["prompt"],
            views=settings["extinction_views"],
        )
    stage("Integrating directional radiance over visible surface elements")
    sh = illuminate(
        xyz,
        rot,
        logs,
        alpha,
        sh,
        job["prompt"],
        settings["visibility_views"],
        degree=settings["export_degree"],
        occlusion=settings,
    )
    xyz, sh, alpha, logs, rot = grow(
        xyz, sh, alpha, logs, rot, job, budget=settings["fiber_budget"]
    )
    stage("Writing the Gaussian PLY")
    path = folder / "native.ply"
    write_gaussians(
        path,
        xyz,
        sh[:, 0],
        sh[:, 1:],
        np.log(alpha / (1 - alpha)),
        logs,
        rot,
        comment="Z-up model units",
    )
    api = job["image_api"]
    settings.update(
        image_model=api["model"], image_size=api["actual_size"], image_api=api
    )
    receipt = {
        "prompt": job["prompt"],
        "image_prompt": job["image_prompt"],
        "seed": job["seed"],
        "method": "chisel",
        "up": "z",
        "source_ply_sha256": sha256(path),
        "source_photo_sha256": sha256(folder / "studio.png"),
        "anchor_used": bool(settings["bundle"]),
        "orbit_center": [0, 0, 0],
        "gaussians": len(xyz),
        "sh_degree": 3,
        "settings": settings,
        "weights": WEIGHTS,
        "source_revision": TRIPO_SOURCE_REVISION,
        "reconstruction_seconds": elapsed + monotonic() - start,
    }
    (folder / "generation.json").write_text(
        json.dumps(receipt, allow_nan=False), encoding="utf-8"
    )
    (folder / "scaffold.npz").unlink()
    for i in range(VIEW_COUNT):
        (folder / f"guide-{i}.png").unlink()


def main(request, mode):
    job = json.loads(request.read_text(encoding="utf-8"))["job"]
    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA is unavailable in the configured model Python environment"
        )
    {"shape": shape, "fit": fit}[mode](request.parent, job)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
