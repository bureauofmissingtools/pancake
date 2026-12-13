"""Recover coherent texture from a pose edit even when individual texels disagree."""

import cv2
import numpy as np


def matte(photo):
    border = np.concatenate([photo[0], photo[-1], photo[:, 0], photo[:, -1]])
    distance = np.abs(photo - np.median(border, 0)).max(2)
    return np.clip((distance - 0.036) / 0.082, 0, 1)


def aligned(source, mask, photo, target, weight):
    """Estimate a smooth deformation on half-resolution silhouettes and shading."""
    size = mask.shape[::-1]

    def matching_image(image, coverage):
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        blend = 0.56 * gray + 0.44 * coverage
        return np.uint8(
            cv2.resize(blend, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA).clip(
                0, 1
            )
            * 255
        )

    support = matte(photo)
    first, second = matching_image(source, mask), matching_image(photo, support)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flow.setFinestScale(0)
    forward = flow.calc(first, second, None)
    backward = flow.calc(second, first, None)

    def warp(image, xy):
        return cv2.remap(
            image, xy, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )

    def coords(shape):
        y, x = np.indices(shape, dtype="f")
        return np.stack([x, y], 2)

    def norm(x):
        return np.linalg.norm(x, axis=2)

    cycle = norm(forward + warp(backward, coords(first.shape) + forward))
    confidence = 1 / (1 + (cycle / 4) ** 2 + (norm(forward) / 22) ** 2)
    # Average motion before resampling. Do not drag individual stitches or
    # scratches into place using noisy subpixel flow on repetitive patterns.
    smooth = cv2.GaussianBlur(forward * confidence[..., None], (0, 0), 10)
    smooth /= (cv2.GaussianBlur(confidence, (0, 0), 10) + 0.06)[..., None]
    xy = coords(mask.shape) + 2 * cv2.resize(smooth, size)
    registered = cv2.remap(
        photo, xy, None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    ).clip(0, 1)
    # An isolated highlight near the background color should not prevent
    # registration over a whole patch. Only close narrow gaps in the edit.
    inner = cv2.morphologyEx(
        support, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    )
    overlap = np.minimum(warp(inner, xy), mask)
    # Suppress background transfer around silhouettes, including small holes.
    core = cv2.erode(cv2.GaussianBlur(overlap, (0, 0), 1.2), np.ones((7, 7), np.uint8))
    stable = np.clip((core - 0.38) / 0.55, 0, 1)
    discrepancy = np.abs(cv2.GaussianBlur(registered - source, (0, 0), 14)).mean(2)
    similarity = 1 / (1 + (discrepancy / 0.34) ** 4)
    agreement = cv2.resize(cv2.GaussianBlur(confidence, (0, 0), 10), size)
    share = stable * similarity * (0.60 + 0.38 * agreement)
    return target + share[..., None] * (registered - target), np.maximum(weight, share)


def target(source, mask, photo):
    """Retain a bounded fraction of consistent optical flow for the 3D solve."""

    def gray(x):
        return cv2.cvtColor(np.uint8(np.clip(x * 255, 0, 255)), cv2.COLOR_RGB2GRAY)

    src, ref = gray(source), gray(photo)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flow.setFinestScale(0)
    f = flow.calc(src, ref, None)
    b = flow.calc(ref, src, None)
    y, x = np.indices(src.shape, dtype="f")
    grid = np.stack([x, y], 2)

    def sample(im, offset):
        return cv2.remap(
            im, grid + offset, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )

    length = np.linalg.norm(f, axis=2)
    cycle = np.linalg.norm(f + sample(b, f), axis=2)
    full = sample(photo, f)
    error = np.abs(cv2.GaussianBlur(full - source, (0, 0), 6)).mean(2)
    trust = np.exp(-((length / 58) ** 2 + (cycle / 4) ** 2 + (error / 0.32) ** 2))
    left = np.minimum(1.6, 0.27 * length) * trust
    warped = sample(photo, f * (1 - left / length.clip(1e-6))[:, :, None])
    interior = cv2.erode(mask, np.ones((5, 5), "uint8"))
    weight = np.clip((interior - 0.32) / 0.63, 0, 1) * trust
    # Use the original projection outside supported correspondences.
    return source + weight[:, :, None] * (warped - source), weight
