"""Constrain visible surface slopes during the eight-camera splat solve."""

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from runtime import stage


def slopes(normals, pose):
    """Log-depth derivatives scaled by the focal length, in raster coordinates."""
    x, y, z = normals.unbind(-1)
    k = pose[1][0]
    u = (torch.arange(x.shape[1], device=x.device) + 0.5 - k[0, 2]) / k[0, 0]
    v = (torch.arange(x.shape[0], device=x.device) + 0.5 - k[1, 2]) / k[1, 1]
    facing = z - x * u[None] + y * v[:, None]
    gradient = torch.stack([x, -y], 2) / facing[..., None].clamp_min(0.3)
    return gradient, ((facing - 0.37) / 0.36).clamp(0, 1)


@torch.no_grad()
def predict(observations, model, seed):
    from diffusers import MarigoldNormalsPipeline

    stage("Estimating surface slopes from the registered photographs")
    pipeline = MarigoldNormalsPipeline.from_pretrained(
        model,
        torch_dtype=torch.float16,
        variant="fp16",
        local_files_only=True,
        use_safetensors=True,
    ).to("cuda")
    pipeline.set_progress_bar_config(disable=True)
    targets = []
    for i, (pose, ref, w, mask) in enumerate(observations):
        image = Image.fromarray((ref * 255).clamp(0, 255).round().byte().cpu().numpy())
        normals = pipeline(
            image,
            num_inference_steps=4,
            processing_resolution=896,
            match_input_resolution=True,
            generator=torch.Generator(device="cuda").manual_seed(seed ^ (0x57B4F + i)),
        ).prediction[0]
        grad, facing = slopes(
            torch.as_tensor(np.array(normals, copy=True), device=w.device), pose
        )
        interior = -F.max_pool2d(-mask[..., 0][None], 11, 1, 5)[0]
        weight = facing * w * ((interior - 0.7) / 0.28).clamp(0, 1)
        targets.append((grad, weight))
    return targets


def penalty(depth, pose, target, radius):
    """Robust centered differences. Ignore occlusion boundaries and grazing rays."""
    slope, weight = target
    z = depth.clamp_min(0.01).log()
    focal = pose[1][0, 0, 0]
    core = slice(radius, -radius)
    dx = z[core, 2 * radius :] - z[core, : -2 * radius]
    dy = z[2 * radius :, core] - z[: -2 * radius, core]
    measured = torch.stack((dx, dy), 2) * (focal / (2 * radius))
    good = measured.detach().abs().amax(2) < 3.5
    error = measured - slope[core, core]
    return (
        (weight[core, core] * good)[..., None] * (error.square() + 0.015).sqrt()
    ).mean()


def draw(cloud, pose, target, radius):
    from gsplat.rendering import rasterization

    side = len(target[1])
    rgbz, matte, _ = rasterization(
        *cloud, *pose, side, side, packed=True, sh_degree=2, render_mode="RGB+ED"
    )
    frame = rgbz[0, ..., :3] + (1 - matte[0]) * 0.65
    loss = penalty(rgbz[0, ..., 3], pose, target, radius)
    return frame, matte[0], loss, rgbz[0, ..., 3]
