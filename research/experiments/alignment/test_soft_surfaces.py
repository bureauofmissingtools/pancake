"""Exercise the native soft-surface metric without private photographs."""

import unittest
from pathlib import Path

import numpy as np

import soft_surfaces as soft


class SurfaceTests(unittest.TestCase):
    def test_fixed_regions(self):
        counts = {i: len(list(soft.tiles(i))) for i in soft.REGIONS}
        self.assertEqual(counts, {1: 18, 2: 25, 3: 3, 7: 5, 8: 4, 9: 3, 12: 6, 15: 1})
        for number, expected in counts.items():
            self.assertEqual(
                len({(x, y) for _, _, x, y in soft.tiles(number)}), expected
            )

    def test_gain_phase_and_error_are_distinct(self):
        wave = np.tile(np.sin(np.arange(352, dtype=np.float32) / 6), (352, 1))
        template = soft.band(100 + wave)
        gain, corr, error = soft.metrics(template, soft.band(120 + wave / 2))
        np.testing.assert_allclose([gain, corr, error], [0.5, 1, 0.5], atol=1e-4)
        np.testing.assert_allclose(soft.metrics(template, -template), [-1, -1, 2])
        flat = np.zeros_like(template)
        np.testing.assert_allclose(soft.metrics(template, flat), [0, 0, 1])
        with self.assertRaises(ValueError):
            soft.metrics(flat, template)

    def test_crop_and_inverse_camera_map(self):
        frame = {"transform": [[1, 0, 8], [0, 1, -4]]}
        # Source (134, 119) maps to canvas (126, 123), then to crop (112, 116).
        source = np.arange(480 * 480, dtype=np.float32).reshape(480, 480)
        fused = source[3:423, 22:442]
        camera = soft.output_map(frame, 14, 7)
        np.testing.assert_array_equal(
            soft.sample(source, np.eye(3), 134, 119),
            soft.sample(fused, camera, 134, 119),
        )
        with self.assertRaises(ValueError):
            soft.sample(fused, camera, 100, 119)
        with self.assertRaises(ValueError):
            soft.sample(
                source, np.array([[1, 0, 0], [0, 1, 0], [1, 0, -140]]), 134, 119
            )
        frame["projective_transform"] = np.eye(3).tolist()
        np.testing.assert_allclose(soft.output_map(frame, 0, 0), np.eye(3))

    def test_saved_results_require_order_and_native_rgb16(self):
        files = [Path("1.jpg"), Path("2.jpg")]
        image = np.zeros((3, 4, 3), np.uint16)
        report = {
            "settings": {
                "method": "parfait",
                "alignment": "auto",
                "alignment_reference": "auto",
                "auto_crop": True,
            },
            "registration": {"crop": [1, 2, 4, 3], "frames": [{}, {}]},
            "inputs": ["1.jpg", "2.jpg"],
        }
        soft.validate(report, files, image)
        for wrong in [image.astype(np.uint8), image[:-1], image[..., 0]]:
            with self.assertRaises(ValueError):
                soft.validate(report, files, wrong)
        with self.assertRaises(ValueError):
            soft.validate(report, files[::-1], image)
        report["settings"]["alignment"] = "off"
        with self.assertRaises(ValueError):
            soft.validate(report, files, image)
