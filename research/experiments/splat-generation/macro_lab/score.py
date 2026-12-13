"""Associate one independent grade per audited PLY with the immutable prompt order."""

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit_macro_batch import audit_asset


def summarize(grades):
    if len(grades) != 10 or any(
        type(x) is not int or not 0 <= x <= 100 for x in grades
    ):
        raise ValueError(
            "Ten complete independent grades are required. Never aggregate incomplete trials."
        )
    mean = Fraction(sum(grades), len(grades))
    floor = min(grades)
    return {
        "mean": float(mean),
        "minimum": floor,
        "score": float((7 * mean + 3 * floor) / 10),
        "weakest": [i for i, value in enumerate(grades, 1) if value == floor],
    }


def verify_inputs(folder):
    receipt = json.loads((folder / "generation.json").read_text())
    settings = receipt["settings"]
    files = {"studio.png": receipt["source_photo_sha256"]}
    for path, key in (
        ("study.png", "study_sha256"),
        ("sheet.png", "sheet_sha256"),
        ("reverse.png", "reverse_sha256"),
    ):
        if key in settings:
            files[path] = settings[key]
    for i, digest in enumerate(settings.get("edit_digests", [])):
        files[f"edit-{i}.png"] = digest
    for name, digest in files.items():
        with (folder / name).open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != digest:
                raise ValueError(
                    f"Generated image differs from receipt in {folder / name}"
                )
    return receipt["method"]


def score_batch(batch, cases, grades):
    summary = summarize(grades)
    expected = [batch / f"{i:02}" / "source.ply" for i in range(1, 11)]
    if sorted(batch.glob("*/*.ply")) != expected:
        raise ValueError(
            "Expected one standalone PLY in each of the ten job directories"
        )
    if len({verify_inputs(path.parent) for path in expected}) != 1:
        raise ValueError("All ten jobs must use one method")
    results = []
    for path, case, grade in zip(expected, cases, grades, strict=True):
        audit = audit_asset(path, case)
        results.append(dict(**case, **audit, grade=grade))
    if len({r["sha256"] for r in results}) != 10:
        raise ValueError(
            "A single PLY cannot represent multiple jobs in this benchmark"
        )
    return dict(results=results, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("grades", type=int, nargs=10)
    args = parser.parse_args()
    cases = json.loads((HERE / "cases.json").read_text())
    print(json.dumps(score_batch(args.batch, cases, args.grades), indent=2))


if __name__ == "__main__":
    main()
