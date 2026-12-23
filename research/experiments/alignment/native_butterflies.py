"""Check original-resolution butterfly brackets against half-scale feature tracks."""

import argparse
import json
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from brackets import digest, jpeg_files, plan, tracks
from regression import normalize, project


def observations(files, lag=1):
    """Reproduce the original audit's half-resolution tracking and pixel centers."""
    history = deque(maxlen=lag)
    pairs = []
    for f in files:
        gray = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
        current = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if len(history) == lag:
            xy = tracks(
                history[0],
                current,
                corners=600,
                spacing=12,
                criteria=(cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 40, 0.01),
            )
            pairs.append(2 * xy + 0.5)
        history.append(current)
    return pairs


def score(report, pairs, lag=1):
    """Measure medians on all supported pairs at native resolution."""
    maps = normalize(report)
    errors = []
    for first, second, xy in zip(maps[:-lag], maps[lag:], pairs, strict=True):
        if len(xy) < 8:
            continue
        predicted = project(second @ np.linalg.inv(first), xy[:, :2])
        errors.append(float(np.median(np.linalg.norm(predicted - xy[:, 2:], axis=1))))
    return errors


def run(args):
    args.output.mkdir(parents=True)
    results = []
    for name, _, (directory, pin) in plan("field"):
        if not name.startswith("Stack-"):
            continue
        files = jpeg_files(args.photos / directory)
        if digest(files) != pin:
            raise ValueError(f"Wrong original files for {name}")
        row = {"name": name}
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(observations, files)
            for label, cli in [("before", args.baseline), ("after", args.candidate)]:
                command = [
                    cli.resolve(strict=True),
                    "--check-frames",
                    "--keep-order",
                    "--gpu",
                    "--alignment-mode",
                    "auto",
                    "--alignment-ref",
                    "auto",
                    "--input",
                    *files,
                ]
                proc = subprocess.run(command, capture_output=True, check=True)
                (args.output / f"{name}-{label}.json").write_bytes(proc.stdout)
                row[label] = score(json.loads(proc.stdout), future.result())
            row["tracks"] = sum(map(len, future.result()))
            row["unsupported"] = len(files) - 1 - len(row["before"])
        results.append(row)
        print(name, row["tracks"], flush=True)
    (args.output / "results.json").write_text(json.dumps(results, allow_nan=False))
    for label in ("before", "after"):
        values = [v for row in results for v in row[label]]
        print(
            label,
            len(values),
            np.percentile(values, [50, 95]),
            sum(v > 5 for v in values),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("photos", "baseline", "candidate", "output"):
        parser.add_argument(key, type=Path)
    cv2.setNumThreads(1)
    run(parser.parse_args())
