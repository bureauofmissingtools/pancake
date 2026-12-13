"""Continue material colors across the object using dense DINOv3 correspondences."""

import numpy as np
import torch
import torch.nn.functional as F
from harmonics import DC
from texture import cameras


@torch.no_grad()
def encode(encoder, image, mask):
    """Describe both appearance and shape, with more weight on grayscale shape."""
    x = image.permute(2, 0, 1)[None]
    gray = x.mean(1, keepdim=True).expand_as(x)
    mean = x.new_tensor([0.485, 0.456, 0.406])[None, :, None, None]
    spread = x.new_tensor([0.229, 0.224, 0.225])[None, :, None, None]
    pair = (torch.cat((x, gray)) - mean) / spread
    middle = []
    handle = encoder.blocks[20].register_forward_hook(
        lambda module, args, output: middle.append(output)
    )
    try:
        final = encoder(pair.to(next(encoder.parameters()).dtype))
    finally:
        handle.remove()
    keys = []
    for layer in [middle[0], final]:
        vec = F.normalize(layer[:, 5:].float(), dim=2)
        keys.extend([0.60 * vec[0], 0.80 * vec[1]])
    descriptor = F.normalize(torch.cat(keys, 1), dim=1)
    coverage = F.avg_pool2d(mask[None, None], 16).flatten()
    pigment = F.avg_pool2d(x * mask, 16).flatten(2)[0].T / coverage[:, None].clamp_min(
        0.05
    )
    return descriptor, pigment, coverage


def transfer(reference, query):
    """Soft, many-to-many transport with an explicit unmatched state."""
    keys, pigment, mask = reference
    descriptors, observed, inside = query
    available = mask > 0.90
    if available.sum() < 8:
        return torch.zeros_like(observed), torch.zeros_like(inside)
    similarity = descriptors @ keys[available].T
    values, idx = similarity.topk(8, dim=1)
    probabilities = F.softmax(values / 0.031, 1)
    matches = pigment[available][idx]
    target = (probabilities[:, :, None] * matches).sum(1)
    dispersion = (probabilities * (matches - target[:, None]).square().sum(2)).sum(1)
    confidence = ((values[:, 0] - 0.45) / 0.30).clamp(0, 1) * torch.exp(-dispersion * 5)
    confidence *= ((inside - 0.5) * 2).clamp(0, 1)
    # Keep most shading contrast. A color absent from the reference can undergo
    # a stronger brightness correction than one supported by other materials.
    distance = torch.cdist(observed, pigment[available]).amin(1)
    delta = target - observed
    luma = delta.mean(1, keepdim=True)
    bias = (0.31 + 0.51 * (distance / 0.22).clamp(0, 1))[:, None]
    return (delta + (bias - 1) * luma).clamp(-0.48, 0.48), confidence


def integrate(encoder, xyz, rot, logs, alpha, sh, photo, views=16, size=512):
    from gsplat.rendering import rasterization

    center = (xyz.max(0) + xyz.min(0)) / 2
    factor = 0.405 / np.ptp(xyz, axis=0).max()
    p, q, s, a, c = [
        torch.as_tensor(v, dtype=torch.float32, device="cuda").contiguous()
        for v in ((xyz - center) * factor, rot, np.exp(logs) * factor, alpha, sh)
    ]
    pic = torch.as_tensor(photo, device="cuda", dtype=torch.float32)

    def resize(x):
        return F.interpolate(x.permute(2, 0, 1)[None], size=(size, size), mode="area")[
            0
        ].permute(1, 2, 0)

    mask = resize(torch.any(pic != 120, dim=2, keepdim=True).float())[:, :, 0]
    ref = encode(encoder, resize(pic / 255), mask)
    total = torch.zeros((len(xyz), 4), device="cuda")
    for v, k in cameras(size, views):
        rgb, coverage, _ = rasterization(
            p, q, s, a, c, v, k, size, size, sh_degree=2, packed=True
        )
        image = (rgb[0] + (1 - coverage[0]) * 120 / 255).clamp(0, 1)
        delta, trust = transfer(ref, encode(encoder, image, coverage[0, :, :, 0]))
        target = torch.cat([delta * trust[:, None], trust[:, None]], 1).T.reshape(
            1, 4, size // 16, size // 16
        )
        target = F.interpolate(
            target, size=(size, size), mode="bilinear", align_corners=False
        )
        probe = torch.zeros_like(total, requires_grad=True)
        frame, _, _ = rasterization(p, q, s, a, probe, v, k, size, size, packed=True)
        total += torch.autograd.grad(
            frame, probe, target.permute(0, 2, 3, 1).contiguous()
        )[0]
    change = total[:, :3] / (0.42 + total[:, 3:])
    # Limit movement to the smooth correction field. Individual marks remain.
    result = c[:, 0] + (0.76 / DC) * change
    return result.cpu().numpy(), float(change.abs().mean())
