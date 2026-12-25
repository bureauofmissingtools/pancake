"""Check a focus jump and a weak initial reference on pinned field brackets."""

import argparse
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np

from brackets import digest, jpeg_files
from native_butterflies import observations, score


def render(cli, folder, paths):
    """Save the cropped PNG and its own alignment report in a new directory."""
    folder.mkdir(parents=True)
    command = [
        cli, "--gpu", "--keep-order", "--method", "parfait",
        "--alignment-mode", "auto", "--alignment-ref", "auto", "--auto-crop",
        "--registration-report", "--json", "--bit-depth", "8",
        "--output", folder / "final.png", "--input", *paths,
    ]
    report = json.loads(subprocess.check_output(command))
    (folder / "report.json").write_text(json.dumps(report["registration"]))


def shadow(folder, report):
    """Sample the background in _B108478 coordinates under any anchor and crop."""
    first = report["frames"][0]
    mapping = first.get("projective_transform") or [*first["transform"], [0, 0, 1]]
    x, y, w, h = report["crop"]
    image = cv2.imread(str(folder / "final.png"), cv2.IMREAD_GRAYSCALE)
    if image is None or image.shape != (h, w):
        raise ValueError("Missing or mismatched final image")
    patch = cv2.warpPerspective(
        image,
        np.array([[1, 0, -2040], [0, 1, -250], [0, 0, 1]])
        @ mapping
        @ np.array([[1, 0, x], [0, 1, y], [0, 0, 1]]),
        (31, 59),
    )
    return np.median(patch)


def validate(root, outputs, cli=None):
    """Measure in filename order, including the pair split across the rotated ends."""
    pins = json.loads(Path(__file__).with_name("hopper-preview.json").read_text())
    failures = []
    for folder, case in [("hopper-4", "jump"), ("hopper-8", "hopper-8")]:
        files = jpeg_files(root / folder)
        if digest(files) != pins[folder]:
            raise ValueError(f"Unexpected originals for {folder}")
        target = outputs / case
        if cli:
            render(cli, target, files[-3:] + files[:-3] if case == "jump" else files)
        report = json.loads((target / "report.json").read_text())
        frames = report["frames"]
        if len(files) != len(frames):
            raise ValueError("Incomplete frame report")
        if case == "jump":
            level = shadow(target, report)
            print("Shadow patch median", level)
            if level < 9:
                failures.append(f"Shadow patch median {level}")
            report["frames"] = frames[3:] + frames[:3]
        pairs = observations(files)
        errors = score(report, pairs)
        if len(errors) != len(pairs) or not np.isfinite(errors).all():
            raise ValueError(f"Incomplete tracking for {case}")
        if max(errors) >= min(report["canvas"]) / 100:
            failures.append(f"{case} worst median displacement {max(errors):.2f} px")
        print(case, len(errors), round(float(np.median(errors)), 2), round(max(errors), 2))
    if failures:
        raise ValueError(", ".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", type=Path)
    parser.add_argument("outputs", type=Path)
    parser.add_argument("--cli", type=Path, help="Render fresh results before scoring")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    validate(args.photos, args.outputs, args.cli)
