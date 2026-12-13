"""Detect pigment errors using an empirical color gamut from the posed images."""

import cv2
import numpy as np
from scipy import ndimage

BINS = 36


def interior(photo):
    """Conservative pixels unlikely to be mixtures with the background."""
    border = np.concatenate([photo[0], photo[-1], photo[:, 0], photo[:, -1]])
    distance = np.abs(photo - np.median(border, axis=0)).max(2)
    return cv2.erode(np.uint8(distance > 0.086), np.ones((13, 13), np.uint8))


def bins(rgb):
    return tuple(np.rint(rgb.clip(0, 1) * (BINS - 1)).astype(int).T)


def gamut(pictures):
    """Accept a diffuse color if it occurs on a patch in multiple images."""
    votes = np.zeros((BINS,) * 3, np.int32)
    for photo in pictures:
        valid = interior(photo)
        samples = cv2.GaussianBlur(photo, (0, 0), 4)[::3, ::3][valid[::3, ::3] > 0]
        if len(samples) < 128:
            continue
        counts = np.zeros_like(votes)
        np.add.at(counts, bins(samples), 1)
        votes += ndimage.gaussian_filter(counts.astype("f"), 0.65) > max(
            0.9, len(samples) * 0.00016
        )
    reliable = votes >= max(2, len(pictures) // 3)
    if not reliable.any():
        return None
    return ndimage.distance_transform_edt(~reliable).astype("f") / (BINS - 1)


def rescue(frame, mask, photo, ref, weight, distances):
    """Use a direct patch where color disagreement defeated flow registration.

    A large change requires both an unsupported render color and a supported
    photographic target. Near contours, favor the registered target.
    """
    if distances is None:
        return ref, weight

    def lookup(image):
        coords = cv2.GaussianBlur(image, (0, 0), 5).clip(0, 1) * (BINS - 1)
        return ndimage.map_coordinates(
            distances, coords.transpose(2, 0, 1), order=1, mode="nearest"
        )

    mismatch = np.clip((lookup(frame) - 0.045) / 0.14, 0, 1)
    valid = np.clip(1 - lookup(photo) / 0.10, 0, 1) * interior(photo)
    margin = cv2.erode(mask, np.ones((13, 13), np.uint8))
    trust = mismatch * valid * np.clip((margin - 0.52) / 0.44, 0, 1)
    trust = cv2.GaussianBlur(trust, (0, 0), 3) * np.clip(mask, 0, 1)
    mix = trust * (1 - weight)
    return ref + mix[..., None] * (photo - ref), np.maximum(weight, trust)
