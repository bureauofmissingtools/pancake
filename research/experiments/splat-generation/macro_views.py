"""Deterministic, prompt-independent cameras for the Synth asset review."""

from math import atan, degrees, radians, tan

import cv2
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation


REGIONS = {"A": ("Surface", 5), "B": ("Fine structure", 8),
           "C": ("Boundary", 6), "D": ("Reverse", 5)}
# Include both endpoints and the exact center in a two-second sweep at 24 fps.
ANGLES = np.linspace(-20, 20, 49)
STILLS = tuple(range(0, len(ANGLES), 12))
SCALE = 4


def candidates(name, frame, points, radius, image):
    """Approximate the front surface with a coarse depth buffer of Gaussian centers."""
    width, height = (n // SCALE for n in frame.get("size", image.size))
    gray = cv2.resize(np.asarray(image.convert("L")), (width, height), interpolation=cv2.INTER_AREA)
    basis = Rotation.from_quat(frame["quaternion"]).as_matrix()
    local = (points - frame["position"]) @ basis
    depth = -local[:, 2]
    focal = height / (2 * tan(radians(frame["fov"] / 2)))
    x, y = (local[:, :2] * [focal, -focal] / depth[:, None] + [width / 2, height / 2]).T
    inside = np.flatnonzero((x >= 0) & (x < width) & (y >= 0) & (y < height))
    col, row = x[inside].astype(int), y[inside].astype(int)
    z = np.full((height, width), np.inf)
    np.minimum.at(z, (row, col), depth[inside])
    visible = np.isfinite(z)
    # Close small holes in the subsampled cloud. No background color or opaque mask
    # is required, so dark and translucent subjects remain eligible.
    mask = cv2.morphologyEx(visible.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    coverage = cv2.blur(mask.astype(np.float32), (31, 31))
    # Cap contrast and require gradients at both scales to suppress grain. Exclude
    # silhouettes from texture evidence, especially on otherwise smooth subjects.
    def strength(sigma):
        blurred = cv2.GaussianBlur(gray, (0, 0), sigma)
        gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0)
        gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1)
        return np.minimum(cv2.magnitude(gx, gy) / 80, 1)

    detail = cv2.blur(np.minimum(strength(.7), strength(2)) * (distance > 4), (25, 25))
    nearest = cv2.erode(z, np.ones((9, 9), np.uint8))
    farthest = cv2.dilate(np.where(visible, z, 0), np.ones((9, 9), np.uint8))
    relief = np.minimum(np.maximum(farthest - nearest, 0) / (.25 * radius), 1)
    interior = distance / max(width, height) + .25 * coverage
    scores = {"A": interior - .12 * relief, "B": detail + .2 * relief * coverage + .1 * interior,
              "C": coverage * (1 - coverage) * 4 + .6 * relief, "D": interior + .25 * detail}
    # Keep spatial alternatives, including on long, thin subjects.
    front = inside[depth[inside] == z[row, col]]
    for code, score in scores.items():
        values = score[y[front].astype(int), x[front].astype(int)]
        for _ in range(4):
            if not len(values) or values.max() < 0:
                break
            best = values.argmax()
            index = front[best]
            yield code, (float(values[best]), name, points[index], basis[:, 2],
                         [float(x[index] * SCALE), float(y[index] * SCALE)])
            values[(x[front] - x[index])**2 + (y[front] - y[index])**2 < 40**2] = -1


def select_regions(folder, frames, points, radius):
    choices = {key: [] for key in REGIONS}
    for name, frame in frames.items():
        with Image.open(folder / "views" / f"{name}.png") as image:
            # Cycles supplies first-hit points per view, PLYs share one cloud.
            visible = points(name, frame) if callable(points) else points
            for key, option in candidates(name, frame, visible, radius, image):
                choices[key].append(option)

    regions, selected = {}, []
    for key, (label, zoom) in REGIONS.items():
        def priority(option):
            score, _, target, direction, _ = option
            if not selected:
                return score
            separation = min(np.linalg.norm(target - p) for p, _ in selected) / radius
            alignment = max(direction @ d for _, d in selected)
            # Prefer the opposite hemisphere for D. Relax separation only when
            # thin or sparse assets cannot supply four distinct surface patches.
            return (key != "D" or direction @ selected[0][1] <= -.5,
                    alignment < .8 and separation >= .35, alignment < .8,
                    score + .15 * min(separation, 1))

        _, name, target, direction, pixel = max(choices[key], key=priority)
        selected.append((target, direction))
        frame = frames[name]
        fov = degrees(2 * atan(tan(radians(frame["fov"] / 2)) / zoom))
        regions[key] = dict(reason=label, view=name, pixel=pixel, target=target.tolist(),
                            magnification=zoom, fov=fov)
    return regions


def arc_frames(frame, region):
    """Aim the original camera at the target, then orbit in its local horizontal plane."""
    target = np.asarray(region["target"])
    offset = frame["position"] - target
    back = offset / np.linalg.norm(offset)
    up = Rotation.from_quat(frame["quaternion"]).apply([0, 1, 0])
    right = np.cross(up, back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    initial = Rotation.from_matrix(np.column_stack([right, up, back]))
    for angle in ANGLES:
        turn = Rotation.from_rotvec(radians(angle) * up)
        yield {**frame, "position": (target + turn.apply(offset)).tolist(),
               "quaternion": (turn * initial).as_quat().tolist(), "fov": region["fov"]}
