"""Score weak, stationary background texture in eight native butterfly brackets."""

import argparse
import json
import subprocess
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import tifffile

from brackets import digest, jpeg_files, plan

# First-frame grid to native source. Each row pins the one-based donor,
# similarity (a, b, tx, ty) and rectangles (pixel x, pixel y, columns, rows).
# See soft_surfaces.md for selection. No test image changes these locations.
REGIONS = {
    1: [
        (
            20,
            (1.0053594875, 0.0225515732, -208.737512, -73.079345),
            [(503, 292, 3, 5), (564, 2619, 3, 1)],
        )
    ],
    2: [
        (
            20,
            (0.9820494522, -0.0000845313, 51.054277, 43.537955),
            [(315, 307, 3, 5), (180, 2573, 5, 2)],
        )
    ],
    3: [
        (
            20,
            (0.9697375184, 0.0018569501, 187.358962, 123.409247),
            [(1835, 1762, 1, 1), (1847, 2542, 1, 2)],
        )
    ],
    7: [
        (
            40,
            (0.9290941240, 0.0071179821, 184.465924, 172.251073),
            [(107, 184, 1, 2), (299, 184, 1, 1), (299, 568, 1, 2)],
        )
    ],
    8: [(25, (0.9675410448, -0.0048744765, -25.191148, 58.858196), [(491, 184, 1, 4)])],
    9: [
        (20, (0.9853933935, -0.0026702274, -11.341197, 32.625013), [(2381, 334, 3, 1)])
    ],
    12: [
        (31, (0.9480477233, -0.0048423516, 6.710109, 125.646023), [(537, 142, 1, 1)]),
        (35, (0.9428823108, -0.0061239744, 27.793291, 152.819907), [(537, 334, 1, 1)]),
        (
            37,
            (0.9400798611, -0.0050005456, 11.737833, 165.417715),
            [(345, 142, 1, 3), (537, 526, 1, 1)],
        ),
    ],
    15: [
        (38, (0.9588810209, 0.0169863951, 129.409536, 103.663646), [(2699, 307, 1, 1)])
    ],
}
TILE = 192
PAD = 80


def tiles(number):
    for donor, (a, b, tx, ty), rectangles in REGIONS[number]:
        mapping = np.array([[a, -b, tx], [b, a, ty], [0, 0, 1]])
        for x, y, cols, rows in rectangles:
            for col in range(cols):
                for row in range(rows):
                    yield donor, mapping, x + col * TILE, y + row * TILE


def output_map(frame, x, y):
    """Convert donor coordinates to cropped pixels via the reported inverse warp."""
    warp = frame.get("projective_transform") or [*frame["transform"], [0, 0, 1]]
    return np.array([[1, 0, -x], [0, 1, -y], [0, 0, 1]]) @ np.linalg.inv(warp)


def sample(image, mapping, x, y):
    """Fail on clipped support instead of silently dropping a difficult patch."""
    n = TILE + 2 * PAD
    m = mapping @ np.array([[1, 0, x - PAD], [0, 1, y - PAD], [0, 0, 1]])
    corners = m @ np.array([[0, 0, n, n], [0, n, 0, n], [1, 1, 1, 1]])
    z = corners[2]
    if not ((z > 0).all() or (z < 0).all()):
        raise ValueError("Invalid projection")
    xy = (corners[:2] / z).T
    if not ((xy > 2).all() and (xy < np.array(image.shape[::-1]) - 3).all()):
        raise ValueError(f"Clipped support at ({x}, {y})")
    return cv2.warpPerspective(
        image, m, (n, n), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP
    )


def band(image):
    diff = cv2.GaussianBlur(image, (0, 0), 4) - cv2.GaussianBlur(image, (0, 0), 16)
    core = diff[PAD:-PAD, PAD:-PAD]
    return core - core.mean()


def metrics(source, result):
    """Return projection gain, correlation and relative RMS error."""
    energy = np.mean(source**2)
    if energy <= 0:
        raise ValueError("Empty reference signal")
    shared = np.mean(source * result)
    norm = np.sqrt(energy * np.mean(result**2))
    return (
        shared / energy,
        shared / norm if norm else 0.0,
        np.sqrt(np.mean((result - source) ** 2) / energy),
    )


def validate(report, files, rgb):
    reg = report["registration"]
    cfg = report["settings"]
    if not (
        cfg["method"] == "parfait"
        and cfg["auto_crop"]
        and cfg["alignment"] == cfg["alignment_reference"] == "auto"
    ):
        raise ValueError(
            "Expected Parfait with automatic alignment, reference and crop"
        )
    names = [Path(p).name for p in report["inputs"]]
    if len(reg["frames"]) != len(files) or names != [p.name for p in files]:
        raise ValueError("Input order differs from pinned bracket")
    _, _, w, h = reg["crop"]
    if rgb.dtype != np.uint16 or rgb.shape != (h, w, 3):
        raise ValueError("Expected cropped RGB16 TIFF matching the report")


def score(number, files, report, path):
    rgb = tifffile.imread(path)
    validate(report, files, rgb)
    fused = cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2GRAY) / 257
    reg = report["registration"]
    for donor, patches in groupby(tiles(number), key=lambda tile: tile[0]):
        frame = reg["frames"][donor - 1]
        warp = output_map(frame, *reg["crop"][:2])
        orig = cv2.imread(str(files[donor - 1]), cv2.IMREAD_UNCHANGED)
        if orig is None or list(orig.shape[1::-1]) != frame["size"]:
            raise ValueError("Source dimensions differ from registration")
        source = cv2.cvtColor(orig.astype(np.float32), cv2.COLOR_BGR2GRAY)
        for _, mapping, x, y in patches:
            ref = band(sample(source, mapping, x, y))
            output = band(sample(fused, warp @ mapping, x, y))
            yield metrics(ref, output)


def run(args, name, number, files):
    with TemporaryDirectory() as folder:
        if args.cli:
            path = Path(folder) / f"{name}.tif"
            command = [
                args.cli.resolve(strict=True),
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
        else:
            path = args.results / f"{name}.tif"
            report = json.loads(path.with_suffix(".json").read_text())
        return list(score(number, files, report, path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cli", type=Path)
    source.add_argument("--results", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    pins = {name: data for name, _, data in plan("field")}
    pooled = []
    medians = []

    def summary(label, count, values):
        print(f"{label:<9} {count:3}", *(f"{v:8.4f}" for v in values), flush=True)

    print("Stack       n     Gain     Corr    Error")
    for number in REGIONS:
        name = f"Stack-{number:02}"
        directory, pin = pins[name]
        files = jpeg_files(args.photos / directory)
        if digest(files) != pin:
            raise ValueError(f"Wrong original files for {name}")
        scores = run(args, name, number, files)
        pooled.extend(scores)
        medians.append(np.median(scores, axis=0))
        summary(name, len(scores), medians[-1])
    summary("Pooled", len(pooled), np.median(pooled, axis=0))
    summary("Macro", len(pooled), np.mean(medians, axis=0))


if __name__ == "__main__":
    main()
