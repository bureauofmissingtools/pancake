"""Convert a job's geometry-guided image edit to registered, lighting-suppressed detail."""

import cv2
import numpy as np
from PIL import Image

from .runtime import atomic_json


def align(guide, edit):
    """Bidirectional registration. Ignore inconsistent flow and avoid imprinting silhouettes."""
    size = 1024
    guide = cv2.resize(guide, (size, size), interpolation=cv2.INTER_CUBIC)
    edit = cv2.resize(edit, (size, size), interpolation=cv2.INTER_AREA)
    to_gray = lambda a: cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    src, dst = map(to_gray, (guide, edit))
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    fwd = flow.calc(src, dst, None)
    back = flow.calc(dst, src, None)
    xy = np.indices(src.shape, dtype=np.float32)[::-1].transpose(1, 2, 0) + fwd
    warp = lambda a: cv2.remap(a, xy, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    confidence = np.exp(-np.sum((fwd + warp(back))**2, 2) / 42 - np.sum(fwd**2, 2) / 14000)
    blur = lambda x, s: cv2.GaussianBlur(x, (0,0), s)
    lum = np.log(.08 + warp(dst).astype(np.float32) / 255)
    # Local contrast in diffuse observations is a proxy, not a measured height map.
    fine = lum - blur(lum, 2.4)
    mid = blur(lum, 1.5) - blur(lum, 15)
    confidence *= np.exp(-np.abs(lum - blur(lum, 2))**2 * 8)
    confidence = blur(confidence, 2)
    pigment = (fine + .65 * mid) * 1.45
    height = fine * 1.85 + .33 * mid
    roughness = (blur(abs(fine), 2) - blur(abs(fine), 16)) * 3 - .45 * mid
    planes = np.stack((pigment, height, roughness), axis=2)
    return np.clip(128 + confidence[..., None] * planes * 255, 0, 255).astype(np.uint8), float(confidence.mean())


def register(folder):
    def tiles(path):
        with Image.open(path) as im:
            a = np.array(im.convert("RGB"))
        return [part for row in np.array_split(a, 2) for part in np.array_split(row, 2, axis=1)]

    maps, scores = zip(*(align(a,b) for a,b in zip(tiles(folder/"guide.png"), tiles(folder/"paint.png"))))
    atlas = np.vstack((np.hstack(maps[:2]), np.hstack(maps[2:])))
    Image.fromarray(atlas).save(folder / "maps.png")
    atomic_json(folder / "registration.json", {"mean_confidence": scores})
