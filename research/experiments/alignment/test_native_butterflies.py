"""Opt-in check of Auto and Parfait on Stacks 06 and 17. Run from pancake/ with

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

WOOD_PAD = 80  # Five standard deviations beyond the measured region.


class NativeScoringTests(unittest.TestCase):
    def test_leg_check_catches_a_single_missing_row_inside_the_crop(self):
        report = {
            "canvas": [2304, 3072],
            "crop": [1702, 1852, 100, 140],
            "frames": [{"status": "aligned"}] * 19 + [{"status": "reference"}],
        }
        rgb = np.full((140, 100, 3), 120 * 257, dtype=np.uint16)
        rgb[10:130, 40:56] = 80 * 257
        with TemporaryDirectory() as folder:
            path = Path(folder) / "leg.tif"
            tifffile.imwrite(path, rgb)
            self.assertEqual(check_leg(report, path), 16)
            rgb[74, 40:56] = 120 * 257
            tifffile.imwrite(path, rgb)
            with self.assertRaisesRegex(SystemExit, "lost leg detail"):
                check_leg(report, path)

    def test_wood_transfer_requires_the_source_pattern(self):
        x = np.arange(320, dtype=np.float32)
        wave = np.tile(8 * np.cos(2 * np.pi * x / 40), (320, 1))
        source = 120 + wave
        gain, corr = wood_metrics(source, 115 + 0.75 * wave)
        self.assertAlmostEqual(gain, 0.75, places=4)
        self.assertAlmostEqual(corr, 1.0, places=4)
        gain, corr = wood_metrics(source, 120 - wave)
        self.assertLess(gain, 0)
        self.assertLess(corr, 0)
        noise = np.random.default_rng(42).normal(120, 30, wave.shape).astype(np.float32)
        _, corr = wood_metrics(source, noise)
        self.assertLess(abs(corr), 0.2)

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


def shaft_row(x):
    """Fixed shaft trace relative to frame 40's right box at (1800, 815)."""
    line = np.interp(x, [38, 238, 258, 298, 407], [285, 242, 236, 215, 179])
    return np.rint(line).astype(int)


def boundary_metrics(region):
    """Measure native luma before sampling either side of the right antenna."""
    x = np.arange(38, 408)
    y = shaft_row(x)

    def blur(sigma):
        return cv2.GaussianBlur(region, (0, 0), sigma)

    def sides(image, cols, start, stop):
        distance = np.array([-1, 1])[:, None, None] * np.arange(start, stop)[:, None]
        return image[y[cols] + distance, x[cols]]

    # Compare sensor grain on plain orange, away from the wing shadow. Track
    # adjacent 40 × 10 strips too, so a narrow ring cannot hide in the median.
    high = cv2.blur(abs(region - blur(0.9)), (11, 11))
    grain = sides(high, slice(130, 330), 30, 171)
    near, far = np.median(grain[:, 5:60]), np.median(grain[:, 105:])
    strips = np.median(grain[:, :140].reshape(2, 14, 10, 5, 40), axis=(2, 4))
    step = np.percentile(abs(np.diff(strips, axis=1)), 97)
    # The soft wing has no abrupt tonal edge here. Protect actual detail on
    # the shaft independently, clipping the contribution of isolated glints.
    wing = sides(abs(blur(1.7) - blur(5)), slice(95), 47, 103)
    rod = (blur(0.65) - blur(2))[y + np.arange(-15, 16)[:, None], x]
    rms = np.sqrt(np.minimum(rod**2, 40**2).mean())
    return near, far, step, np.percentile(wing, 98), rms


def tip_metrics(files, report, rgb):
    """Compare the bright end of the right antenna with registered frame one."""
    x, y, w, h = report["crop"]
    # Coordinates on the reference canvas, padded for the broad filter.
    pad = 100
    left, top, width, height = 2314 - pad, 848 - pad, 176 + 2 * pad, 179 + 2 * pad
    u, v = left - x, top - y
    if u < 0 or v < 0 or u + width > w or v + height > h:
        raise ValueError("Stack-06 crop clips the right antenna tip check")
    first = report["frames"][0]
    warp = first.get("projective_transform") or [*first["transform"], [0, 0, 1]]
    matrix = np.array(warp) @ np.array([[1, 0, left], [0, 1, top], [0, 0, 1]])
    photo = cv2.imread(str(files[0]), cv2.IMREAD_COLOR)
    donor = cv2.warpPerspective(
        cv2.cvtColor(photo.astype(np.float32), cv2.COLOR_BGR2GRAY),
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
    )
    patch = rgb[v : v + height, u : u + width].astype(np.float32)
    result = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY) / 257

    def detail(a):
        band = cv2.GaussianBlur(a, (0, 0), 3) - cv2.GaussianBlur(a, (0, 0), 23)
        return band[pad:-pad, pad:-pad].ravel()

    a, b = detail(donor), detail(result)
    if not a.std() or not b.std():
        return 0.0, 0.0
    return np.dot(a, b) / np.dot(a, a), np.corrcoef(a, b)[0, 1]


def shaft_metrics(region):
    """Measure connected width and columns much wider than a single 15-30 px shaft."""
    dark = region < 85
    stats = cv2.connectedComponentsWithStats(dark.astype(np.uint8))[2]
    span = stats[1:, cv2.CC_STAT_WIDTH].max(initial=0) / region.shape[1]
    height = len(dark) - dark.argmax(axis=0) - dark[::-1].argmax(axis=0)
    return span, np.mean(dark.any(axis=0) & (height > 40))


def wood_metrics(source, fused):
    """Measure signed contrast transfer and correlation on matched, padded luma."""

    def band(luma):
        detail = cv2.GaussianBlur(luma, (0, 0), 4) - cv2.GaussianBlur(luma, (0, 0), 16)
        core = detail[WOOD_PAD:-WOOD_PAD, WOOD_PAD:-WOOD_PAD]
        return core - core.mean()

    a, b = band(source), band(fused)
    if a.std() == 0 or b.std() == 0:
        return 0.0, 0.0
    shared = np.mean(a * b)
    return shared / np.mean(a * a), shared / (a.std() * b.std())


def check_result(files, report, output):
    """Check tracked motion, antenna shafts and defocused wood in one fusion."""
    reference = [
        i for i, f in enumerate(report["frames"]) if f["status"] == "reference"
    ]
    x, y, w, h = report["crop"]
    rgb = tifffile.imread(output)
    if rgb.dtype != np.uint16 or rgb.shape != (h, w, 3):
        raise ValueError("Stack-06 needs a cropped RGB16 TIFF matching its report")
    if reference != [39] or report["canvas"] != [3072, 2304]:
        raise ValueError("Stack-06 needs native frame 40 coordinates and matching crop")
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY) // 257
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
        if side == "right":
            patch = rgb[top - y : bottom - y, left - x : right - x].astype(np.float32)
            luma = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY) / 257
            near, far, step, wing, rod = boundary_metrics(luma)
            print(
                f"Stack-06 right antenna: grain near {near:.3f}, far {far:.3f}, "
                f"step97 {step:.3f}, wing98 {wing:.3f}, shaft RMS {rod:.3f}"
            )
            # Allow a sub-code tolerance for very quiet backgrounds. Keep
            # at least ~95% of the original shaft contrast (13.73 codes RMS).
            if abs(near - far) > max(0.07, 0.2 * far) or step > 0.15:
                failures.append("grain boundary")
            if wing > 2:
                failures.append("wing boundary")
            if rod < 13:
                failures.append("softened shaft")
    gain, corr = tip_metrics(files, report, rgb)
    print(f"Stack-06 right tip: gain {gain:.3f}, correlation {corr:.3f}")
    if gain < 0.60 or corr < 0.90:
        failures.append("soft antenna tip")
    # Frame 40 has the strongest repeatable wood detail here, although the wood
    # never fully resolves. Compare at fixed coordinates without refitting.
    anchor = cv2.imread(str(files[39]), cv2.IMREAD_UNCHANGED)
    if anchor is None or anchor.dtype != np.uint8 or anchor.shape != (2304, 3072, 3):
        raise ValueError("Expected the original Stack-06 frame 40 RGB8 JPEG")
    # Report less distinct areas too, keeping the two high-signal regions
    # as independent pass criteria so improvement elsewhere cannot mask a loss.
    for name, left, top, width, height in [
        ("wood-left", 224, 1360, 416, 220),
        ("wood-inner", 730, 1340, 290, 260),
        ("wood-far", 224, 1130, 416, 180),
        ("wood-right", 2180, 1440, 420, 300),
        ("wood-low", 2260, 1810, 280, 120),
    ]:
        x0, x1 = left - WOOD_PAD, left + width + WOOD_PAD
        y0, y1 = top - WOOD_PAD, top + height + WOOD_PAD
        if not (x <= x0 < x1 <= x + w and y <= y0 < y1 <= y + h):
            raise ValueError(f"Stack-06 crop cuts off the padded {name} test region")
        original = anchor[y0:y1, x0:x1].astype(np.float32)
        result = rgb[y0 - y : y1 - y, x0 - x : x1 - x].astype(np.float32)
        gain, corr = wood_metrics(
            cv2.cvtColor(original, cv2.COLOR_BGR2GRAY),
            cv2.cvtColor(result, cv2.COLOR_RGB2GRAY) / 257,
        )
        print(f"Stack-06 {name}: gain {gain:.3f}, correlation {corr:.3f}")
        faint = name in {"wood-right", "wood-low"}
        minimum_gain, minimum_corr = (0.65, 0.65) if faint else (0.85, 0.90)
        if not (gain >= minimum_gain and corr >= minimum_corr):
            failures.append(name)
    if failures:
        raise SystemExit("Stack-06 failed " + ", ".join(failures))


def check_leg(report, output):
    """A blurred leg must not disappear into the gray background."""
    refs = [i for i, f in enumerate(report["frames"]) if f["status"] == "reference"]
    x, y, w, h = report["crop"]
    if refs != [19] or report["canvas"] != [2304, 3072]:
        raise ValueError("Stack-17 needs native frame 20 coordinates")
    if not (x <= 1707 and y <= 1862 and x + w >= 1797 and y + h >= 1982):
        raise ValueError("Stack-17 crop cuts off the leg")
    rgb = tifffile.imread(output)
    if rgb.dtype != np.uint16 or rgb.shape != (h, w, 3):
        raise ValueError("Stack-17 needs a cropped RGB16 TIFF matching its report")
    leg = rgb[1862 - y : 1982 - y, 1707 - x : 1797 - x]
    gray = cv2.cvtColor(leg, cv2.COLOR_RGB2GRAY) // 257
    width = (gray < 90).sum(axis=1).min()
    if width < 16:
        raise SystemExit(f"Stack-17 lost leg detail, minimum dark width {width} px")
    return width


def check_stack(photos, cli, bracket):
    directory, pin = next(data for name, _, data in plan("field") if name == bracket)
    files = jpeg_files(photos / directory)
    if digest(files) != pin:
        raise ValueError(f"Wrong original files for {bracket}")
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
        if bracket == "Stack-06":
            check_result(files, report, output)
        else:
            width = check_leg(report, output)
            print(f"Stack-17 leg: minimum dark width {width} px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", type=Path)
    parser.add_argument("--cli", type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    for stack in ("Stack-06", "Stack-17"):
        check_stack(args.photos, args.cli, stack)
