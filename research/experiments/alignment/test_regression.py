"""Contracts for alignment experiment scoring and reconstruction."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import brackets
import compare
import measure
import regression


class ScoringTests(unittest.TestCase):
    def test_provisional_is_warned_but_still_scores_geometry(self):
        frames = [{"p95_px": 0, "status": "reference"}] + [
            {"p95_px": e, "status": s}
            for e, s in [
                (2.0, "aligned"),
                (2.01, "aligned"),
                (11, "provisional"),
                (8, "uncertain"),
                (5, "missing"),
                (3, "fallback"),
            ]
        ]
        rows = [{"split": "holdout", "methods": {"pancake-auto": {"frames": frames}}}]
        summary = measure.summarize(rows)["holdout"]["pancake-auto"]
        self.assertEqual(summary["unflagged_over_2_px"], 1)
        self.assertEqual(summary["median_scene_p95_px"], 11)

    def test_rebuild_existing_legacy_inputs(self):
        with TemporaryDirectory() as folder:

            def build():
                files, *_ = measure.fixture(601, "rigid", Path(folder), None)
                return brackets.digest(files)

            self.assertEqual(build(), build())

    def test_no_leakage(self):
        dev = brackets.PINS["dev"]
        holdout = brackets.PINS["holdout"]
        for key in ("renders", "videos"):
            families = [
                {v.split("/")[-1].partition("_")[0] for v in group[key]}
                for group in (dev, holdout)
            ]
            self.assertTrue(families[0].isdisjoint(families[1]))
        seeds = [
            {p[1] for _, group, p in brackets.plan(split) if group == "synthetic"}
            for split in ("dev", "holdout")
        ]
        self.assertTrue(seeds[0].isdisjoint(seeds[1]))

    def test_reanchoring_does_not_change_pose(self):
        a = measure.pose(100, 80, shift=(7, 12), angle=0.03)
        b = measure.pose(100, 80, shift=(1, 2), perspective=(0.05, -0.05))
        frames = [{"projective_transform": m.tolist()} for m in [a, b @ a]]
        _, mapped = regression.normalize({"frames": frames})
        np.testing.assert_allclose(mapped, b, atol=1e-12)

    def test_warning_blank_and_observable_geometry_are_distinct(self):
        case = {"truth": [np.eye(3)] * 3, "blanks": [1]}
        maps = [np.eye(3)] + [measure.pose(400, 300, shift=(4, 0))] * 2
        result = regression.geometry(
            case, [400, 300], maps, ["reference", "uncertain", "provisional"]
        )
        self.assertEqual(result["errors"], [4.0])
        self.assertEqual(result["silent"], 0)
        self.assertEqual(result["missed"], 0)

    def test_unsupported_pairs_are_counted(self):
        case = {"pairs": [[0, 1, []], [1, 2, [[0, 0, 3, 4]]]]}
        result = regression.observed(case, [np.eye(3)] * 3)
        self.assertEqual(result["unsupported"], 1)
        self.assertEqual(result["adjacent"], [5.0])

    def test_missing_stack_and_changed_input_fail_closed(self):
        with self.assertRaises(ValueError):
            compare.groups("dev", [])
        row = {"name": "test", "group": "synthetic", "fingerprint": "a", "frames": 3}
        with self.assertRaises(ValueError):
            list(compare.paired([row], [dict(row, fingerprint="b")]))
        with self.assertRaises(ValueError):
            list(compare.paired([row], [dict(row, errors=[3])]))

    def test_tails_cannot_hide_in_the_median(self):
        row = {
            "frames": 102,
            "seconds": 0,
            "kib": 1,
            "crop": 0.93,
            "errors": [0] * 101,
            "last": 0,
        }
        original = compare.stats([row])
        change = compare.stats([dict(row, errors=[0] * 100 + [10], last=10)])
        self.assertIn("over2", compare.check(original, change))
        self.assertIn("last_p95", compare.check(original, change))


if __name__ == "__main__":
    unittest.main()
