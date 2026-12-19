"""Independent contracts for experimental coordinate directions and lack of evidence."""

import unittest

import cv2
import numpy as np

import challengers
from measure import pose


class PrototypeTests(unittest.TestCase):
    def test_similarity_recovers_roll_zoom_and_motion(self):
        image = np.random.default_rng(7).random((180, 240), dtype=np.float32)
        image = cv2.GaussianBlur(image, (0, 0), 1.2)
        truth = pose(240, 180, scale=1.012, angle=0.018, shift=(4, -3))
        other = cv2.warpPerspective(
            image, truth, (240, 180), borderMode=cv2.BORDER_REFLECT
        )
        estimate, confidence = challengers.fit(image, other)
        self.assertGreater(confidence, 0.8)
        np.testing.assert_allclose(estimate, truth, atol=0.15)

    def test_blank_is_not_evidence(self):
        blank = np.full((180, 240), 0.25, np.float32)
        self.assertEqual(challengers.fit(blank, blank)[1], 0)

    def test_graph_recovers_interior_anchor(self):
        truth = [
            pose(240, 180, shift=(5 * i, -3 * i), scale=1 + 0.01 * i, angle=0.02 * i)
            for i in range(4)
        ]
        links = {
            (i, j): (b @ np.linalg.inv(a), 0.99)
            for i, a in enumerate(truth)
            for j, b in enumerate(truth)
            if i < j
        }
        maps = challengers.graph(links, 4, 2, 240)
        np.testing.assert_allclose(maps, truth, atol=0.01)


if __name__ == "__main__":
    unittest.main()
