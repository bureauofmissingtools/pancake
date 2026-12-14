"""Small first-pass evidence derived from the lossless v16 render stream.

Diagnostics select evidence. They never assign points or identify materials.
"""

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from macro_views import ANGLES, REGIONS


BACKGROUND = (25, 25, 25)  # FullSplatRenderer.clearColor
TILE = (200, 160)
SAMPLES = tuple(range(0, len(ANGLES), 6))


def foreground(rgb):
    return np.max(np.abs(rgb.astype(np.int16) - BACKGROUND), axis=2) > 6


def sphere(folder, names):
    """Keep even thin silhouettes intact and preserve the original view order."""
    sheet = Image.new("RGB", (8 * 180, 8 * 162), "#191919")
    labels = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for i, name in enumerate(names):
        with Image.open(folder / "views" / f"{name}.png") as source:
            mask = Image.fromarray(foreground(np.asarray(source)))
            thumbnail = source.crop(mask.getbbox()) if mask.getbbox() else source.copy()
        thumbnail.thumbnail((176, 140), Image.Resampling.LANCZOS)
        x, y = i % 8 * 180, i // 8 * 162
        sheet.paste(thumbnail, (x + (180 - thumbnail.width) // 2, y + (140 - thumbnail.height) // 2))
        labels.text((x + 4, y + 141), name, fill="white", font=font)
    sheet.save(folder / "sphere.png")


def detail(image):
    """Take an unscaled native crop near the tracked point, avoiding empty space."""
    w, h = image.size
    cw, ch = min(512, w), min(448, h)
    mask = foreground(np.asarray(image))
    options = []
    for dy in (0, -1, 1):
        for dx in (0, -1, 1):
            x = max(0, min(w - cw, (w - cw) // 2 + dx * cw // 3))
            y = max(0, min(h - ch, (h - ch) // 2 + dy * ch // 3))
            coverage = mask[y:y+ch, x:x+cw].mean()
            # Leave some background at a silhouette so a boundary stays visible.
            score = min(coverage, .8) - .08 * (abs(dx) + abs(dy))
            options.append((score, (x, y, x + cw, y + ch)))
    box = max(options, key=lambda pair: pair[0])[1]
    return image.crop(box), box


def tile(image):
    return cv2.resize(np.asarray(image), TILE, interpolation=cv2.INTER_AREA)


def transitions(tiles):
    """Compare all adjacent pairs after estimating surface motion.

    A local peak catches brief changes that can disappear between the nine
    regular samples. Measure silhouette turnover separately from color.
    """
    gray = [cv2.cvtColor(im, cv2.COLOR_RGB2GRAY) for im in tiles]
    masks = [foreground(im) for im in tiles]
    grid = np.indices(gray[0].shape, dtype=np.float32)[::-1].transpose(1, 2, 0)
    changes, overlap, highlights = [], [], []
    for i, (a, b) in enumerate(zip(gray, gray[1:])):
        flow = cv2.calcOpticalFlowFarneback(a, b, None, .5, 3, 15, 2, 5, 1.2, 0)
        # Smooth local motions so a single glint does not define its own reference.
        uv = grid + cv2.blur(flow, (21, 21))

        def warp(arr):
            return cv2.remap(arr, uv, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

        current, following = tiles[i], warp(tiles[i+1])
        color = cv2.absdiff(current, following).max(axis=2)
        contrast = cv2.absdiff(cv2.Laplacian(a, cv2.CV_32F), cv2.Laplacian(warp(b), cv2.CV_32F))
        changes.append(float(cv2.blur(color + .25 * contrast, (5, 5)).max()))
        common = masks[i] & foreground(following)
        overlap.append(float(np.mean(masks[i] ^ foreground(following))))
        # Local high luminance can also be white pigment. This is a cue to
        # inspect, never proof of a reflection or an optical defect.
        bright = common & (a > 185) & (a.astype(float) > cv2.blur(a, (21, 21)) + 20)
        if bright.sum() >= 12:
            highlights.append(float(np.median(color[bright])))

    def spikes(values, floor):
        median = np.median(values)
        mad = np.median(np.abs(values - median))
        return np.flatnonzero(values > median + max(floor, 6 * mad)).tolist()

    jumps = spikes(changes, 24)
    occlusions = spikes(overlap, .012)
    flags = []
    if jumps:
        flags.append("appearance jump")
    if occlusions:
        flags.append("occlusion change")
    if len(highlights) >= 32 and np.median(highlights) < 3:
        flags.append("surface-aligned bright marks")
    if max(changes) < 3:
        flags.append("nearly invariant")
    # Prefer anomalous pairs over ordinary motion. Always show both sides
    # of the strongest transition and a third sample from elsewhere.
    importance = np.array(changes) + 255 * np.array(overlap)
    peaks = sorted(set(jumps + occlusions))
    peak = max(peaks or range(len(changes)), key=importance.__getitem__)
    other = max((i for i in range(len(changes)) if i not in SAMPLES and abs(i - peak) > 3),
                key=importance.__getitem__)
    return dict(flags=flags, transitions=peaks, diagnostic_frames=[peak, peak + 1, other])


def motion_sheet(directory, key, tiles):
    if len(tiles) != len(ANGLES):
        raise ValueError(f"Incomplete {key} sweep")
    diagnostics = transitions(tiles)
    width, height = TILE
    sheet = Image.new("RGB", (3 * width, 4 * (height + 22)), "#202124")
    labels = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for j, i in enumerate([*SAMPLES, *diagnostics["diagnostic_frames"]]):
        x, y = j % 3 * width, j // 3 * (height + 22)
        sheet.paste(Image.fromarray(tiles[i]), (x, y))
        labels.text((x + 5, y + height + 2), f"{key}   {ANGLES[i]:+g}°   f{i:02d}",
                    fill="white" if j < 9 else "#ffce51", font=font)
    sheet.save(directory / "motion.png")
    return diagnostics


def standard_files():
    return ["sphere.png", *(f"macro/{key}/{name}.png" for key in REGIONS for name in ("detail", "motion"))]
