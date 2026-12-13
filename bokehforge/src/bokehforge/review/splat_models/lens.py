"""Full-frame photographic supervision with visibility-adaptive densification."""

import numpy as np
import torch
from fresco import target
from harmonics import unit
from PIL import Image
from texture import blur, cameras

SIDE = 1152


def tetrahedron(points, *, axial=False, broad=False):
    """Four equal solid angles. Fit the focal length to each projection."""
    directions = unit(
        np.array([[1, 1, 1], [-1, -1, 1], [1, -1, -1], [-1, 1, -1]], float)
    )
    if axial:
        axis = np.linalg.eigh(np.cov(points.T))[1][:, -1]
        directions = np.vstack((directions, axis, -axis))
    if broad:
        thin = np.linalg.eigh(np.cov(points.T))[1][:, 0]
        directions = np.vstack((directions, thin, -thin))
    for back in directions:
        up = [0.0, 1.0, 0.0] if abs(back[2]) > 0.97 else [0.0, 0.0, 1.0]
        right = unit(np.cross(up, back))
        view = np.eye(4)
        view[:3, :3] = [right, np.cross(right, back), -back]
        view[2, 3] = 1.0
        proj = points @ view[:3, :3].T + view[:3, 3]
        uv = proj[:, :2] / proj[:, 2:]
        lo, hi = uv.min(0), uv.max(0)
        focal = 0.82 * SIDE / np.max(hi - lo)
        x, y = (SIDE - focal * (lo + hi)) / 2
        yield view, np.array([[focal, 0, x], [0, focal, y], [0, 0, 1]])


def tensor(a):
    return torch.as_tensor(a, device="cuda", dtype=torch.float32).contiguous()


def parameters(xyz, rot, logs, alpha, sh, *, axial=False, broad=False):
    center = (xyz.min(0) + xyz.max(0)) * 0.5
    scale = 0.4 / np.ptp(xyz, 0).max()
    points = (xyz - center) * scale
    poses = [
        (tensor(v)[None], tensor(k)[None])
        for v, k in tetrahedron(points, axial=axial, broad=broad)
    ]
    return center, scale, poses


def draw(p, q, s, a, c, pose, size=SIDE):
    from gsplat.rendering import rasterization

    rgb, mask, _ = rasterization(
        p, q, s, a, c, *pose, size, size, packed=True, sh_degree=2
    )
    return rgb[0] + (1 - mask[0]) * 0.65, mask[0]


def guide(folder, xyz, rot, logs, alpha, sh, *, axial=False, broad=False):
    center, scale, poses = parameters(
        xyz, rot, logs, alpha, sh, axial=axial, broad=broad
    )
    data = [
        tensor(v)
        for v in ((xyz - center) * scale, rot, np.exp(logs) * scale, alpha, sh)
    ]
    for i, pose in enumerate(poses):
        rgb, _ = draw(*data, pose)
        Image.fromarray((rgb * 255).round().clamp(0, 255).byte().cpu().numpy()).save(
            folder / f"guide-{i}.png"
        )


def band(rgb, width=7):
    return rgb - blur(rgb.permute(2, 0, 1)[None], width)[0].permute(1, 2, 0)


def split(scene, observations, center, scale, budget):
    from gsplat.rendering import rasterization
    from refine import subdivide

    xyz, sh, alpha, logs, rot = scene
    p, q, s, a, c = [
        tensor(v)
        for v in ((xyz - center) * scale, rot, np.exp(logs) * scale, alpha, sh)
    ]
    evidence = torch.zeros((len(a), 2), device="cuda")
    for pose, ref, w, _ in observations:
        predicted, _ = draw(p, q, s, a, c, pose)
        deficit = band(ref - predicted).abs().mean(2)
        # The derivative with respect to emission is the footprint's visible
        # contribution after occlusion. Use it to accumulate unsatisfied detail.
        probe = torch.zeros_like(evidence, requires_grad=True)
        values = rasterization(p, q, s, a, probe, *pose, SIDE, SIDE, packed=True)[0]
        weights = torch.stack([w * deficit, w], -1)
        evidence += torch.autograd.grad(values, probe, weights[None].contiguous())[0]
    deficit, area = evidence.T
    priority = (0.01 + deficit / (0.25 + area)) * torch.sqrt(area / (0.6 + area))
    return subdivide(*scene, budget=budget, priority=priority.cpu().numpy())


def reframe(image, mask):
    """Recover a global translation and uniform zoom, including rectangular edits."""
    import cv2

    pixels = np.asarray(image, dtype="f") / 255
    h, w = pixels.shape[:2]
    border = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    bg = np.median(border, axis=0)
    distance = np.max(np.abs(pixels - bg), axis=2)

    def box(binary):
        y, x = np.where(binary)
        if len(x) < 128:
            return None
        lo, hi = np.quantile(np.stack([x, y], axis=1), [0.004, 0.996], axis=0)
        return (lo + hi) * 0.5, (hi - lo).max()

    template = box(mask > 0.55)
    obj = box(distance > 0.125)
    scale = SIDE / max(h, w)
    middle = np.array([w, h]) * 0.5
    center = np.full(2, SIDE * 0.5)
    if obj and template and obj[1] > 1:
        zoom = template[1] / obj[1]
        if 0.70 < zoom / scale < 1.45:
            scale = zoom
            middle = obj[0]
            center = template[0]
    matrix = np.column_stack([np.eye(2) * scale, center - scale * middle])
    return cv2.warpAffine(
        pixels,
        matrix,
        (SIDE, SIDE),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).clip(0, 1)


def fit(
    folder,
    xyz,
    rot,
    logs,
    alpha,
    sh,
    budget,
    steps,
    *,
    patches,
    geometry,
):
    center, scale, poses = parameters(xyz, rot, logs, alpha, sh, axial=True, broad=True)
    cloud = [
        tensor(v)
        for v in ((xyz - center) * scale, rot, np.exp(logs) * scale, alpha, sh)
    ]
    observations = []
    guards = []
    pictures = []
    for i, pose in enumerate(poses):
        rgb, mask = draw(*cloud, pose)
        matte = mask[..., 0].cpu().numpy()
        photo = reframe(Image.open(folder / f"edit-{i}.png").convert("RGB"), matte)
        pictures.append(photo)
    from aperture import edges, lift

    cloud[0] = lift(*cloud, poses, pictures, draw, SIDE)
    xyz = cloud[0].cpu().numpy() / scale + center
    from spectrum import gamut, rescue

    distances = gamut(pictures)
    for pose, photo in zip(poses, pictures, strict=True):
        rgb, mask = draw(*cloud, pose)
        matte = mask[..., 0].cpu().numpy()
        frame = rgb.cpu().numpy()
        ref, weight = target(frame, matte, photo)
        ref, weight = rescue(frame, matte, photo, ref, weight, distances)
        from fresco import aligned

        ref, weight = aligned(frame, matte, photo, ref, weight)
        mask = edges(mask, photo)
        observations.append((pose, tensor(ref), tensor(weight), mask))
    from chisel import draw as draw_slopes
    from chisel import predict

    slopes = predict(observations, *geometry)
    for pose in cameras(448, 12):
        rgb, mask = draw(*cloud, pose, 448)
        guards.append((pose, rgb, mask))
    scene = (xyz, sh, alpha, logs, rot)
    for limit in [min(720000, budget), budget]:
        scene = split(scene, observations, center, scale, limit)
    xyz, sh, alpha, logs, rot = scene
    p, q, s, a, c = [
        tensor(v)
        for v in ((xyz - center) * scale, rot, np.exp(logs) * scale, alpha, sh)
    ]
    from anchor import assign

    ownership, patches["camera_agreement"] = assign(
        p, q, s, a, observations, grid=patches["patch_grid"]
    )
    color = torch.zeros_like(c[:, :1], requires_grad=True)
    opacity = torch.zeros_like(a, requires_grad=True)
    move = torch.zeros_like(p, requires_grad=True)
    width = torch.zeros_like(s, requires_grad=True)
    optimizer = torch.optim.Adam([color, opacity, move, width], lr=0.065, eps=1e-11)
    radius = (0.56 * s.amax(1, keepdim=True)).clamp(0.00007, 0.00068)

    radius = 1.8 * radius

    def state():
        return (
            p + radius * move.tanh(),
            q,
            s * torch.exp(0.21 * width.tanh()),
            torch.sigmoid(a.logit(eps=1e-6) + 0.44 * opacity.tanh()),
            torch.cat([c[:, :1] + 1.59 * color.tanh(), c[:, 1:]], 1),
        )

    period = len(poses) + 1
    from runtime import stage

    for i in range(steps):
        if i % 25 == 0 or i == steps - 1:
            stage(f"Fitting geometry and color ({i + 1}/{steps})")
        optimizer.param_groups[0]["lr"] = 0.064 * (1 - 0.93 * i / steps)
        if i % period == len(poses):
            pose, ref, mask = guards[(i // period) % len(guards)]
            frame, matte = draw(*state(), pose, 448)
            loss = (
                0.48 * (matte - mask).abs().mean() + 0.18 * (frame - ref).abs().mean()
            )
        else:
            pose, ref, w, mask = observations[i % period]
            current = state()
            frame, matte, slope_error, _ = draw_slopes(
                current, pose, slopes[i % period], 2 + 2 * ((i // period) % 2)
            )
            diff = frame - ref
            high = band(diff)
            # Keep the low frequencies shared across views. Only the
            # dominant camera needs to explain fine surface markings.
            owner = ownership[i % period]
            low = diff - high
            loss = (
                (0.08 + w[..., None])
                * (
                    0.60 * (low.square() + 0.00015).sqrt()
                    + (0.10 + 0.42 * owner) * (diff.square() + 0.00015).sqrt()
                    + 1.84 * owner * high.abs()
                )
            ).mean()
            loss += 0.034 * slope_error
            loss += 0.36 * (matte - mask).abs().mean()
        loss += 0.002 * move.square().mean() + 0.00083 * (
            opacity.square().mean() + color.square().mean() + width.square().mean()
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    with torch.no_grad():
        points, _, sigma, alpha, coeff = state()
        return (
            points.cpu().numpy() / scale + center,
            rot,
            np.log(sigma.cpu().numpy() / scale),
            alpha.cpu().numpy(),
            coeff.cpu().numpy(),
            [float(o[2].mean()) for o in observations],
        )
