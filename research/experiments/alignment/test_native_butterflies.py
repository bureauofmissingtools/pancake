"""Opt-in check of Auto on the original Stack-06. Run from pancake/ with

python ../research/experiments/alignment/test_native_butterflies.py \\
    /path/to/pancake-sample-images --cli target/release/pancake-cli
"""

import argparse
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile

import native_butterflies as native
from brackets import digest, jpeg_files, plan


class NativeScoringTests(unittest.TestCase):
    def test_five_frame_lag_uses_both_endpoints(self):
        frames = [{"transform": [[1, 0, i * i], [0, 1, 0]]} for i in range(7)]
        pairs = [np.tile([1, 2, x, 2], (8, 1)) for x in (26, 39)]
        self.assertEqual(native.score({"frames": frames}, pairs, lag=5), [0, 3])

    def test_connected_antenna_gap_and_duplicate_are_distinct(self):
        region = np.full((100, 100), 125, np.uint8)
        region[10:25] = 35
        self.assertEqual(shaft_metrics(region), (1, 0))
        region[:, 40:60] = 125
        self.assertEqual(shaft_metrics(region), (0.4, 0))
        region[70:85] = 35
        self.assertEqual(shaft_metrics(region), (1, 0.8))


def shaft_metrics(region):
    """Measure connected width and columns much wider than a single 15-30 px shaft."""
    dark = region < 85
    stats = cv2.connectedComponentsWithStats(dark.astype(np.uint8))[2]
    span = stats[1:, cv2.CC_STAT_WIDTH].max(initial=0) / region.shape[1]
    height = len(dark) - dark.argmax(axis=0) - dark[::-1].argmax(axis=0)
    return span, np.mean(dark.any(axis=0) & (height > 40))


def check_result(files, report, output):
    """Check tracked motion and the visible shafts in the same native fusion."""
    reference = [
        i for i, f in enumerate(report["frames"]) if f["status"] == "reference"
    ]
    x, y, w, h = report["crop"]
    gray = cv2.cvtColor(tifffile.imread(output), cv2.COLOR_RGB2GRAY) // 257
    if reference != [39] or report["canvas"] != [3072, 2304] or gray.shape != (h, w):
        raise ValueError("Stack-06 needs native frame 40 coordinates and matching crop")
    failures = []
    # One of the 35 lag-five pairs has fewer than eight reciprocal matches.
    for lag, minimum in [(1, 39), (5, 34)]:
        pairs = native.observations(files, lag=lag)
        errors = native.score(report, pairs, lag=lag)
        median = np.median(errors) if errors else np.inf
        print(
            f"Stack-06 lag {lag}: {len(errors)}/{len(pairs)} pairs, "
            f"median {median:.3f} px"
        )
        if len(errors) < minimum or not np.isfinite(errors).all() or median > 5:
            failures.append(f"lag {lag}")
    # Shaft interiors against the orange background in frame 40, excluding clubs,
    # wing and head. Dark strokes here are isolated enough to count separated copies.
    for side, left, top, right, bottom in [
        ("left", 420, 575, 1260, 1210),
        ("right", 1800, 815, 2280, 1260),
    ]:
        if not (x <= left < right <= x + w and y <= top < bottom <= y + h):
            raise ValueError(f"Stack-06 crop cuts off the {side} test region")
        span, wide = shaft_metrics(gray[top - y : bottom - y, left - x : right - x])
        print(f"Stack-06 {side} antenna: connected {span:.1%}, wide {wide:.1%}")
        if span < 0.90 or wide > 0.10:
            failures.append(f"{side} antenna")
    if failures:
        raise SystemExit("Stack-06 failed " + ", ".join(failures))


def check_stack(photos, cli):
    directory, pin = next(data for name, _, data in plan("field") if name == "Stack-06")
    files = jpeg_files(photos / directory)
    if digest(files) != pin:
        raise ValueError("Wrong original files for Stack-06")
    with TemporaryDirectory() as folder:
        output = Path(folder) / "stack.tif"
        command = [
            cli.resolve(strict=True),
            "--gpu",
            "--keep-order",
            "--method",
            "parfait",
            "--alignment-mode",
            "auto",
            "--alignment-ref",
            "auto",
            "--json",
            "--registration-report",
            "--bit-depth",
            "16",
            "--output",
            output,
            "--input",
            *files,
        ]
        report = json.loads(subprocess.check_output(command))["registration"]
        check_result(files, report, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", type=Path)
    parser.add_argument("--cli", type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    check_stack(args.photos, args.cli)
