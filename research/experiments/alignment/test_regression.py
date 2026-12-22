"""Contracts for alignment experiment scoring and reconstruction."""

import unittest
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import anchored
import brackets
import compare
import measure
import native_butterflies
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
        splits = ("dev", "holdout", "confirmation", "unseen", "long-motion")
        for key in ("renders", "videos"):
            families = [
                {
                    v.split("/")[-1].partition("_")[0]
                    for v in brackets.PINS[split].get(key, [])
                }
                for split in splits
            ]
            for first, second in combinations(families, 2):
                self.assertTrue(first.isdisjoint(second))
        seeds = [
            {p[1] for _, group, p in brackets.plan(split) if group == "synthetic"}
            for split in splits
        ]
        for first, second in combinations(seeds, 2):
            self.assertTrue(first.isdisjoint(second))

    def test_focus_donors_can_be_many_frames_apart(self):
        truth = [np.eye(3)] * 31
        case = {
            "truth": truth,
            "stations": [[[i, j] for j in range(7)] for i in range(31)],
            "donor_frames": list(range(0, 31, 5)),
        }
        result = regression.geometry(case, [480, 360], truth, ["aligned"] * 31)
        self.assertEqual(result["part"], [15, 10, 5, 0, 5, 10, 15])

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

    def test_failed_first_placement_does_not_move_other_landmarks(self):
        # Frame zero was left in place despite a known 7 px translation.
        # The last frame is correct in the actual render coordinate system.
        truth = [
            np.eye(3),
            measure.pose(400, 300, shift=(7, 0)),
            measure.pose(400, 300, shift=(11, 0)),
        ]
        transforms = [np.eye(3), np.eye(3), measure.pose(400, 300, shift=(4, 0))]
        report = {
            "canvas": [400, 300],
            "frames": [
                {"status": status, "projective_transform": matrix.tolist()}
                for status, matrix in zip(
                    ["uncertain", "reference", "aligned"], transforms, strict=True
                )
            ],
        }
        metrics = anchored.residuals({"truth": truth}, report)
        self.assertEqual(metrics["errors"], [7.0, 0.0])
        self.assertEqual(metrics["silent"], 0)
        pairs = anchored.pair_errors({"truth": truth}, report)
        np.testing.assert_allclose(pairs, [7.0, 7.0, 0.0])

    def test_native_pair_direction_and_minimum_support(self):
        origin = np.eye(3)
        moved = measure.pose(400, 300, shift=(7, -1))
        report = {
            "frames": [
                {"projective_transform": m.tolist()} for m in (origin, moved, origin)
            ]
        }
        xy = np.tile([10.0, 10.0, 17.0, 9.0], (8, 1))
        self.assertEqual(native_butterflies.score(report, [xy, xy[:7]]), [0.0])
        with self.assertRaises(ValueError):
            native_butterflies.score(report, [xy])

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
