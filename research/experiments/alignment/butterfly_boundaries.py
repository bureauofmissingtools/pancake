"""Compare two native Parfait exports on all 20 pinned butterfly brackets.

Pass a CLI executable or a directory of Stack-NN.tif and Stack-NN.json
pairs for each version. Regions are fixed by the baseline and shared by both
versions. These scores only measure discontinuities and strong contours.
Use soft_surfaces.py to check the fidelity of real background texture.
"""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile

from brackets import digest, jpeg_files, plan
from soft_surfaces import validate


def read(root, files, name, scratch):
    """Render in a fresh directory or validate an existing native export."""
    if root.is_dir():
        path = root / f"{name}.tif"
        report = json.loads(path.with_suffix(".json").read_text())
    else:
        path = scratch / f"{name}.tif"
        command = [
            root.resolve(strict=True),
            "--gpu",
            "--keep-order",
            "--method",
            "parfait",
            "--alignment-mode",
            "auto",
            "--alignment-ref",
            "auto",
            "--auto-crop",
            "--registration-report",
            "--json",
            "--bit-depth",
            "16",
            "--output",
            path,
            "--input",
            *files,
        ]
        report = json.loads(subprocess.check_output(command))
    rgb = tifffile.imread(path)
    validate(report, files, rgb)
    reg = report["registration"]
    geometry = [reg[k] for k in ("crop", "canvas", "frames")]
    return geometry, cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 257


def blur(image, sigma):
    return cv2.GaussianBlur(image, (0, 0), sigma)


def slope(image):
    return cv2.magnitude(
        cv2.Sobel(image, -1, 1, 0, scale=1 / 8),
        cv2.Sobel(image, -1, 0, 1, scale=1 / 8),
    )


def grid(image, smooth, offset):
    """Detect excess curvature at 4-pixel cell boundaries in camera coordinates."""
    filtered = cv2.GaussianBlur(image, (0, 0), sigmaX=0.85, sigmaY=4)
    second = np.abs(
        2 * filtered[32:-32, 32:-32]
        - filtered[32:-32, 31:-33]
        - filtered[32:-32, 33:-31]
    )
    phases = [
        np.mean(second[:, i::4], where=smooth[:, i::4], dtype=np.float64)
        for i in range(4)
    ]
    a, b, c, d = np.roll(phases, offset % 4)
    return 200 * ((b + c) - (a + d)) / max(a + b + c + d, 1e-8)


def strips(image):
    """Pair means for adjacent 16 × 48 pixel rectangles at a 4-pixel stride."""
    mean = cv2.blur(image, (16, 48))[24:-24:4, 8:-8:4]
    return mean[:, :-4], mean[:, 4:]


def measure(before, after, crop):
    """Use the exact same pixels in each version, including both strip directions."""
    base = blur(before, 1.7)
    busy = ((slope(base) > 1) | (abs(base - blur(before, 4)) > 1.8)).astype(np.float32)
    result = []
    for image in (before, after):
        grain = abs(image - blur(image, 0.9))
        jumps, biases = [], []
        for values, texture, excluded, offset in (
            (image, grain, busy, crop[0]),
            (image.T, grain.T, busy.T, crop[1]),
        ):
            a, b = strips(excluded)
            left, right = strips(texture)
            jumps.append(abs(left - right)[(a == 0) & (b == 0)])
            smooth = (excluded == 0)[32:-32, 32:-32]
            biases.append(abs(grid(values, smooth, offset)))
        sample = np.concatenate(jumps)
        if not sample.size or not np.isfinite(biases).all():
            raise ValueError("No measurable background")
        result.extend([np.mean(biases), np.percentile(sample, 99), sample.max()])
    old, new = (slope(blur(g, 1.2)) for g in (before, after))
    # Ignore subpixel edge shifts. Count strong edges with no comparable
    # response even within two pixels of the same location in the other image.
    for a, b in ((old, new), (new, old)):
        result.append(
            np.count_nonzero((a >= 6) & (cv2.dilate(b, np.ones((5, 5), np.uint8)) < 3))
        )
    return np.array(result)


def compare(photos, before, after):
    pins = {name: data for name, _, data in plan("field")}
    print("Bracket    Grid%   P99    Max    Grid%   P99    Max     Lost    New")
    rows = []
    for number in range(1, 21):
        name = f"Stack-{number:02}"
        directory, pin = pins[name]
        files = jpeg_files(photos / directory)
        if digest(files) != pin:
            raise ValueError(f"Wrong original files for {name}")
        with TemporaryDirectory() as first, TemporaryDirectory() as second:
            old, a = read(before, files, name, Path(first))
            new, b = read(after, files, name, Path(second))
        if old != new:
            raise ValueError(f"{name} has different registration or crop")
        row = measure(a, b, old[0])
        print(
            name,
            *(f"{v:6.3f}" for v in row[:6]),
            *(f"{v:6.0f}" for v in row[6:]),
            flush=True,
        )
        rows.append(row)
    data = np.array(rows)
    print("Median  ", *(f"{v:6.3f}" for v in np.median(data[:, :6], axis=0)))
    print("Improved", *(int(n) for n in (data[:, 3:6] < data[:, :3]).sum(axis=0)))
    print("Contour pixels lost and added", *(int(n) for n in data[:, 6:].sum(axis=0)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", type=Path)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    cv2.setNumThreads(1)
    compare(**vars(parser.parse_args()))
