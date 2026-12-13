"""Lift motion in edited camera views onto one smooth displacement field in space."""

import cv2
import numpy as np
import torch
from texture import blur


def motion(render, photo, mask):
    """Estimate displacement where the two images agree on correspondence."""

    def gray(frame):
        mono = cv2.cvtColor(frame.astype("f"), cv2.COLOR_RGB2GRAY)
        return (mono * 255).round().clip(0, 255).astype("uint8")

    a, b = gray(render), gray(photo)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flow.setFinestScale(0)
    forward = flow.calc(a, b, None)
    backward = flow.calc(b, a, None)
    y, x = np.indices(mask.shape, dtype="f")
    xy = np.stack([x, y], 2) + forward

    def lookup(frame):
        return cv2.remap(
            frame, xy, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )

    roundtrip = np.linalg.norm(forward + lookup(backward), axis=2)
    length = np.linalg.norm(forward, axis=2)
    error = np.abs(cv2.GaussianBlur(render - lookup(photo), (0, 0), 6)).mean(2)
    trust = np.exp(-((length / 45) ** 2 + (roundtrip / 3.5) ** 2 + (error / 0.29) ** 2))
    # Flow tangent to an isolated edge is poorly constrained. A structure
    # tensor distinguishes that case from corners and detailed texture.
    tensor = cv2.cornerEigenValsAndVecs(a, 17, 3)
    eig = tensor[:, :, :2]
    axes = tensor[:, :, 2:].reshape(*mask.shape, 2, 2)
    gain = eig / (eig + 0.00004)
    displacement = np.einsum(
        "...ji,...j,...jk,...k->...i", axes, gain, axes, forward, optimize=True
    )
    w = np.clip(mask, 0, 1) * trust * gain.max(2)
    return np.concatenate([displacement * w[:, :, None], w[:, :, None]], 2)


def jacobian(points, view, k):
    """Derivative of a pinhole projection with respect to world coordinates."""
    rot = view[:3, :3]
    cam = points @ rot.T + view[:3, 3]
    depth = cam[:, 2:].clamp_min(0.01)
    uv = cam[:, :2] / depth
    return (
        (rot[:2] - uv[:, :, None] * rot[2])
        * k.diag()[None, :2, None]
        / depth[:, :, None]
    )


def lift(p, q, s, a, c, poses, pictures, draw, side, res=52):
    from gsplat.rendering import rasterization
    from scipy.ndimage import gaussian_filter

    centers = torch.round((p / 0.46 + 0.5) * (res - 1)).clamp(0, res - 1).long()
    node = (centers[:, 0] * res + centers[:, 1]) * res + centers[:, 2]
    equations = p.new_zeros((res**3, 3, 4))
    for pose, image in zip(poses, pictures, strict=True):
        frame, mask = draw(p, q, s, a, c, pose)
        data = motion(frame.cpu().numpy(), image, mask[..., 0].cpu().numpy())
        probe = torch.zeros_like(p, requires_grad=True)
        ad = rasterization(p, q, s, a, probe, *pose, side, side, packed=True)[0]
        obs = torch.autograd.grad(
            ad, probe, torch.as_tensor(data, device=p.device)[None]
        )[0]
        J = jacobian(p, pose[0][0], pose[1][0]) / side
        # Per-voxel normal equations accumulate only the visible contribution
        # of each footprint. Include translation ambiguity along the view ray.
        rhs = torch.cat([J * obs[:, 2:, None], obs[:, :2, None] / side], 2)
        equations.index_add_(0, node, J.transpose(1, 2) @ rhs)
    normal = gaussian_filter(
        equations.cpu().numpy().reshape(res, res, res, 3, 4), (0.95, 0.95, 0.95, 0, 0)
    )
    matrix = normal[..., :3]
    regularizer = 0.055 * np.trace(matrix, axis1=-2, axis2=-1) + 0.14
    matrix += regularizer[..., None, None] * np.eye(3, dtype="f")
    update = np.linalg.solve(matrix, normal[..., 3:])
    grid = torch.as_tensor(update[..., 0].transpose(3, 2, 1, 0).copy(), device=p.device)
    movement = torch.nn.functional.grid_sample(
        grid[None],
        (p / 0.23).reshape(1, -1, 1, 1, 3),
        align_corners=True,
        padding_mode="border",
    )
    field = movement[0, :, :, 0, 0].T
    return p + 0.004 * (field / 0.004).tanh()


def edges(mask, photo):
    """Register edge corrections only where the editor retains nearby contours."""
    # Estimate a soft photographic silhouette against the generated background.
    border = np.concatenate([photo[0], photo[-1], photo[:, 0], photo[:, -1]])
    bg = np.median(border, axis=0)
    distance = np.max(np.abs(photo - bg), axis=2)
    coverage = torch.as_tensor(
        np.clip((distance - 0.038) / 0.094, 0, 1), device=mask.device
    )
    area = blur(mask.permute(2, 0, 1)[None], 19)[0, 0]
    edge = 4 * area * (1 - area)
    return mask + 0.40 * edge[..., None] * (coverage[..., None] - mask)
