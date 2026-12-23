"""Diagnose frame-zero normalization using the verified registration anchor."""

import argparse
import json
from itertools import combinations
from pathlib import Path

import numpy as np

from compare import check, groups, paired, stats
from regression import geometry, normalize, project, read_case


def residuals(case, report):
    """Keep the physical landmarks fixed. Score frame zero when it isn't the anchor."""
    statuses = [f["status"] for f in report["frames"]]
    (anchor,) = [i for i, status in enumerate(statuses) if status == "reference"]
    maps = normalize(report)
    # Convert each ground-truth landmark to the selected anchor, then apply
    # the measured map from there. No other frame supplies the origin.
    lift = np.linalg.inv(maps[anchor]) @ case["truth"][anchor]
    order = [anchor] + [i for i in range(len(maps)) if i != anchor]
    reordered = {
        "truth": [case["truth"][i] for i in order],
        "blanks": [order.index(i) for i in case.get("blanks", [])],
    }
    if "points" in case:
        reordered["points"] = case["points"]
    row = geometry(
        reordered,
        report["canvas"],
        [maps[i] @ lift for i in order],
        [statuses[i] for i in order],
    )
    return dict(row, anchor=anchor)


def pair_errors(case, report):
    """Worst directional P95 for every unordered pair in a rendered sweep."""
    maps = normalize(report)
    truth = np.array(case["truth"])
    width, height = report["canvas"]
    grid = np.array(
        [
            [x * width, y * height]
            for x in np.linspace(0.1, 0.9, 10)
            for y in np.linspace(0.1, 0.9, 8)
        ]
    )
    landmarks = [project(h, grid) for h in truth]

    def error(i, j):
        transfer = maps[j] @ np.linalg.inv(maps[i])
        residual = project(transfer, landmarks[i]) - landmarks[j]
        return float(np.percentile(np.linalg.norm(residual, axis=1), 95))

    return [max(error(i, j), error(j, i)) for i, j in combinations(range(len(maps)), 2)]


def pair_summary(rows):
    """Summarize all pairs without picking a preferred reference."""
    values = np.array([v for row in rows for v in row["pairs"]])
    return {
        "count": len(values),
        "over2": int(sum(values > 2)),
        "over5": int(sum(values > 5)),
        "median": float(np.median(values)),
        "p95": float(np.percentile(values, 95)),
    }


def compare_anchors(split, cache, before, after):
    def load(folder):
        return groups(split, json.loads((folder / split / "results.json").read_text()))

    original, candidate = load(before), load(after)
    failed = False
    for group, rows in original.items():
        if "errors" not in rows[0]:
            continue
        for first, second in paired(rows, candidate[group]):
            name = first["name"]
            _, case, fingerprint = read_case(cache / split, name)
            for row, directory in [(first, before), (second, after)]:
                report = json.loads((directory / split / f"{name}.json").read_text())
                if (
                    report["fingerprint"] != fingerprint
                    or fingerprint != row["fingerprint"]
                ):
                    raise ValueError(f"Changed fixture at {name}")
                row.update(residuals(case, report))
                if group == "render":
                    row["pairs"] = pair_errors(case, report)
            if first["anchor"] != second["anchor"]:
                raise ValueError(f"Different anchor in {name}")
        a, b = stats(rows), stats(candidate[group])
        failures = check(a, b)
        if group == "render":
            a["all_pairs"] = pair_summary(rows)
            b["all_pairs"] = pair_summary(candidate[group])
        print(
            group,
            json.dumps(
                {"before": a, "after": b, "regressions": failures}, allow_nan=False
            ),
        )
        failed |= bool(failures)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "split", choices=["dev", "holdout", "confirmation", "unseen", "long-motion"]
    )
    for name in ("cache", "before", "after"):
        parser.add_argument(name, type=Path)
    compare_anchors(**vars(parser.parse_args()))
