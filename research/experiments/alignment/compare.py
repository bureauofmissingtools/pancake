"""Check paired alignment regressions. Never silently drop a scene or a track."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from brackets import plan


def stats(rows):
    """Report frame tails and equally weighted worst-in-stack statistics."""

    def flat(key):
        return np.array([x for row in rows for x in row.get(key, [])])

    def total(key):
        return sum(row.get(key, 0) for row in rows)

    summary = {
        "stacks": len(rows),
        "frames": total("frames"),
        "warned": total("warned"),
        "crop": float(np.median([r["crop"] for r in rows])),
        "seconds": total("seconds"),
        "peak_mib": max(r["kib"] for r in rows) / 1024,
    }
    errors = flat("errors")
    if len(errors):
        summary.update(
            observable=len(errors),
            over2=int(sum(errors > 2)),
            silent=total("silent"),
            blank=total("blanks"),
            missed=total("missed"),
            worst_median=float(np.median([max(r["errors"]) for r in rows])),
            last_p95=float(np.percentile([r["last"] for r in rows], 95)),
        )
    else:
        summary.update(unsupported=total("unsupported"), tracks=total("tracks"))
    for key in ("errors", "part", "adjacent", "lag5"):
        values = flat(key)
        if len(values):
            summary[key] = {
                "n": len(values),
                "median": float(np.median(values)),
                "p95": float(np.percentile(values, 95)),
                "over5": int(sum(values > 5)),
            }
    if "rgb_mae" in rows[0]:
        for key in ("gradient_mae", "rgb_mae", "shared_coverage"):
            summary[key] = float(np.mean([r[key] for r in rows]))
    return summary


def groups(split, rows):
    result = defaultdict(list)
    for (name, group, _), row in zip(plan(split), rows, strict=True):
        if (name, group) != (row["name"], row["group"]):
            raise ValueError(f"Missing or unexpected case {name}")
        cohort = (
            ("butterflies" if name.startswith("Stack-") else "other")
            if group == "field"
            else group
        )
        result[cohort].append(row)
    return result


def check(before, after):
    """Absolute allowances in evaluation pixels. Warnings never mask geometric failures."""
    failures = []
    for key in ("over2", "silent", "missed", "unsupported"):
        if after.get(key, 0) > before.get(key, 0):
            failures.append(key)
    for key in ("errors", "part", "adjacent", "lag5"):
        if key in before:
            for metric, tolerance in [("over5", 0), ("median", 0.05), ("p95", 0.25)]:
                if after[key][metric] > before[key][metric] + tolerance:
                    failures.append(f"{key}.{metric}")
    for key, tolerance in [
        ("last_p95", 0.25),
        ("worst_median", 0.05),
        ("rgb_mae", 0.0001),
        ("gradient_mae", 0.0001),
    ]:
        if key in before and after[key] > before[key] + tolerance:
            failures.append(key)
    if after["crop"] < before["crop"] - 0.02:
        failures.append("crop")
    return failures


def paired(previous, current):
    for a, b in zip(previous, current, strict=True):
        for key in ("name", "group", "fingerprint", "frames"):
            if a[key] != b[key]:
                raise ValueError(f"Unpaired {key} at {a['name']}")
        for key in ("errors", "part", "adjacent", "lag5"):
            if len(a.get(key, [])) != len(b.get(key, [])):
                raise ValueError(f"Changed observation count at {a['name']}")
        yield a, b


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "split", choices=["dev", "holdout", "confirmation", "unseen", "field"]
    )
    parser.add_argument("results", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()

    def read(directory):
        rows = json.loads((directory / args.split / "results.json").read_text())
        return groups(args.split, rows)

    result = read(args.results)
    baseline = read(args.baseline) if args.baseline else {}
    failed = False
    for key, rows in result.items():
        current = stats(rows)
        print(key, json.dumps(current, allow_nan=False))
        if key in baseline:
            pairs = list(paired(baseline[key], rows))
            failures = check(stats(baseline[key]), current)
            for metric in ("errors", "adjacent", "lag5", "part"):
                delta = [
                    (max(b[metric]) - max(a[metric]), b["name"])
                    for a, b in pairs
                    if a.get(metric)
                ]
                if delta:
                    print(
                        metric,
                        "better/worse by >0.25 px",
                        sum(v < -0.25 for v, _ in delta),
                        sum(v > 0.25 for v, _ in delta),
                        "worst change",
                        max(delta),
                    )
            if failures:
                failed = True
                print(key, "REGRESSION", *failures)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
