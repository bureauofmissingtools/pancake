"""Contracts for the research view's overlay of the CLI's sampled shares."""

import unittest

import numpy as np

from review import area_evidence, sampled_sources


class SampleGrid(unittest.TestCase):
    def test_crop_coordinates_partial_coverage_and_last_sample(self):
        # First sample missing, step 3 in x and 2 in y. Ignore unsampled pixels.
        pixels = np.zeros((129, 259, 3), dtype=np.uint16)
        pixels[0, 3] = [65535, 30000, 0]
        pixels[128, 258] = [65535, 1023, 1]
        pixels[2, 1] = [65535, 500, 1]
        grid = sampled_sources(pixels, [40, 9, 259, 129], [{"dominant_share": 0.5}] * 2)
        self.assertEqual((grid["dx"], grid["dy"]), (3, 2))
        self.assertEqual(grid["rows"][0][:2], [-1, 0])
        self.assertEqual(grid["rows"][-1][-1], 1)

    def test_missing_invalid_and_mismatched_attribution(self):
        for pixel in (None, [0, 0, 0], [65535, 10, 2], [65535, 10, 1]):
            with self.subTest(pixel=pixel), self.assertRaises(ValueError):
                image = None if pixel is None else np.array([[pixel]], dtype=np.uint16)
                sampled_sources(image, [0, 0, 1, 1], [{"dominant_share": 0.5}] * 2)


class AreaEvidence(unittest.TestCase):
    def test_cropped_box_distinguishes_detail_source_from_blend(self):
        photo = np.array([[255, 255, 255, 255], [255, 20, 21, 10]], dtype=np.uint8)
        sources = np.zeros((2, 4, 3), dtype=np.uint16)
        sources[1, 1:3] = [65535, 1024, 1]
        area = {"bounds": [101, 201, 3, 1], "donor": 0}
        frames = [{"status": "aligned"}, {"status": "provisional"}]
        (result,) = area_evidence([area], [100, 200, 4, 2], photo, sources, frames)
        self.assertEqual(result["leader"], 1)
        self.assertEqual(result["donorShare"], 0)
        self.assertEqual(result["fallbackShare"], 1)
        self.assertAlmostEqual(result["dark"], 2 / 3)

    def test_rejects_reference_box_outside_crop(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            list(
                area_evidence(
                    [{"bounds": [0, 0, 1, 1]}], [1, 0, 1, 1], np.zeros((1, 1)), None, []
                )
            )


if __name__ == "__main__":
    unittest.main()
