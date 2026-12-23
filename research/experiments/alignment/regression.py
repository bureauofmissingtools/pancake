"""Run the shipping CLI on a fixed split and score the complete output."""

import argparse
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

import fused_quality
from brackets import SPLITS, digest, plan, verify
from measure import WARNED, evaluate


def read_case(cache, name):
    folder = cache / name
    meta = (folder / "case.json").read_bytes()
    case = json.loads(meta)
    files = [folder / f for f in case["files"]]
    if digest(files) != case["pin"]:
        raise ValueError(f"Changed pixels in {folder}")
    return files, case, hashlib.sha256(meta).hexdigest()


def capture(args, name):
    """Use a dedicated CLI process for each bracket so peak RSS is per run."""
    files, _, fingerprint = read_case(args.cache, name)
    path = args.output / f"{name}.json"
    with TemporaryDirectory() as tmp:
        stats = Path(tmp) / "stats"
        command = [
            "/usr/bin/time",
            "-o",
            stats,
            "-f",
            "%e %M",
            args.cli,
            "--check-frames",
            "--keep-order",
            "--cpu",
            "--alignment-mode",
            "auto",
            "--alignment-ref",
            "auto",
            "--input",
            *files,
        ]
        proc = subprocess.run(command, text=True, capture_output=True, check=False)
        if proc.returncode:
            raise ValueError(f"{name}: {proc.stderr}")
        report = json.loads(proc.stdout)
        seconds, kib = stats.read_text().split()
        report.update(seconds=float(seconds), kib=int(kib), fingerprint=fingerprint)
        if len(report["frames"]) != len(files):
            raise ValueError(f"Incomplete result for {name}")
        path.write_text(json.dumps(report, allow_nan=False))
        print(name, seconds, flush=True)


def normalize(report):
    """Express maps relative to frame zero, irrespective of the selected anchor."""
    maps = [
        np.asarray(
            frame.get("projective_transform") or [*frame["transform"], [0, 0, 1]]
        )
        for frame in report["frames"]
    ]
    first = np.linalg.inv(maps[0])
    return [m @ first for m in maps]


def project(matrix, points):
    xy = points @ matrix[:2, :2].T + matrix[:2, 2]
    return xy / (points @ matrix[2, :2] + matrix[2, 2])[:, None]


def geometry(case, size, maps, statuses):
    """Score all observable geometry, including warnings and wrong stationary maps."""
    w, h = size
    grid = [
        [x * w, y * h, 1]
        for x in np.linspace(0.1, 0.9, 10)
        for y in np.linspace(0.1, 0.9, 8)
    ]
    points = np.array(case.get("points", grid))
    truth = np.array(case["truth"])
    frames = evaluate(zip(maps, statuses, strict=True), truth, points)
    blank = case.get("blanks", [])
    # A failed frame zero contaminates all normalized comparisons.
    errors = [f["p95_px"] for i, f in enumerate(frames) if i and i not in blank]
    silent = sum(
        f["p95_px"] > 2 and f["status"] not in WARNED and statuses[0] not in WARNED
        for i, f in enumerate(frames)
        if i and i not in blank
    )
    row = {
        "errors": errors,
        "last": errors[-1],
        "silent": silent,
        "blanks": len(blank),
        "missed": sum(statuses[i] not in WARNED for i in blank),
    }
    if case.get("stations"):
        # One sharp donor per station. The target is the middle frame's subject pose.
        poses = np.array(case["stations"])
        middle = len(poses) // 2
        indices = case.get("donor_frames", range(len(poses)))
        if len(poses) != len(maps) or len(indices) != len(poses[middle]):
            raise ValueError(
                "Expected one focus donor per station and one pose per frame"
            )
        donors = [
            project(np.linalg.inv(maps[i]) @ truth[i], poses[i, j : j + 1])[0]
            for j, i in enumerate(indices)
        ]
        target = project(np.linalg.inv(maps[middle]) @ truth[middle], poses[middle])
        row["part"] = np.linalg.norm(donors - target, axis=1).tolist()
    return row


def observed(case, maps):
    """Keep trackability visible. Include moving detail and never fit a consensus."""
    row = {"adjacent": [], "lag5": [], "unsupported": 0, "tracks": 0}
    for i, j, matches in case["pairs"]:
        if not matches:
            row["unsupported"] += 1
            continue
        xy = np.array(matches)
        predicted = project(maps[j] @ np.linalg.inv(maps[i]), xy[:, :2])
        error = np.linalg.norm(predicted - xy[:, 2:], axis=1)
        row["adjacent" if j == i + 1 else "lag5"].append(float(np.median(error)))
        row["tracks"] += len(matches)
    return row


def score(args, name):
    files, case, fingerprint = read_case(args.cache, name)
    report = json.loads((args.output / f"{name}.json").read_text())
    if report["fingerprint"] != fingerprint or len(report["frames"]) != len(files):
        raise ValueError(f"Different case in {name}")
    size = report["canvas"]
    maps = normalize(report)
    statuses = [f["status"] for f in report["frames"]]
    if set(statuses) - {
        "stationary",
        "aligned",
        "reference",
        "provisional",
        "uncertain",
    }:
        raise ValueError(f"Invalid Auto registration statuses for {name}")
    _, _, w, h = report["crop"]
    row = {
        "name": name,
        "group": case["group"],
        "frames": len(files),
        "seconds": report["seconds"],
        "kib": report["kib"],
        "warned": sum(s in WARNED for s in statuses),
        "crop": w * h / (size[0] * size[1]),
        "fingerprint": fingerprint,
    }
    if "truth" in case:
        row.update(geometry(case, size, maps, statuses))
    else:
        row.update(observed(case, maps))
    if case["group"] == "render":
        with TemporaryDirectory() as tmp:
            sources = [cv2.imread(str(f)) for f in files]
            ref = cv2.imread(str(files[0].parent / "reference.png"))
            output, support = fused_quality.render(
                args.cli,
                Path(tmp) / "fusion",
                sources,
                maps,
                np.array(case["truth"]),
                tuple(size),
            )
            row.update(fused_quality.compare(output, ref, support))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["capture", "score", "run"])
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    args.cache = args.cache.resolve() / args.split
    args.output = args.output.resolve() / args.split
    args.cli = args.cli.resolve(strict=True)
    verify(args.cache, args.split)
    args.output.mkdir(parents=True, exist_ok=args.action == "score")
    cv2.setNumThreads(1)
    os.environ.update(RAYON_NUM_THREADS="2", OMP_NUM_THREADS="2")
    names = [name for name, _, _ in plan(args.split)]
    with ThreadPoolExecutor(args.jobs) as pool:
        if args.action != "score":
            list(pool.map(lambda n: capture(args, n), names))
        if args.action != "capture":
            rows = list(pool.map(lambda n: score(args, n), names))
            (args.output / "results.json").write_text(
                json.dumps(rows, indent=2, allow_nan=False) + "\n"
            )


if __name__ == "__main__":
    main()
