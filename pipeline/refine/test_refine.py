"""Synthetic tests. python -B -m unittest pipeline.refine.test_refine"""

import unittest

import numpy as np
from scipy.spatial import cKDTree

from .matching import evaluate, suppress
from .profiles import PAD, mask_and_relief, scan


class Matching(unittest.TestCase):
    def test_conflict(self):
        xy = np.array([[45.0, 0], [0, 0]])
        ref = np.array([[0.0, 0], [100, 0]])
        scores = np.array([2.0, 1.0])
        stats = evaluate(xy, ref, scores, 1.0, verify=True)
        greedy = evaluate(xy, ref, scores, 1.0, optimal=False)
        self.assertEqual(stats["curve"][0]["tp"], 2)
        self.assertEqual(greedy["curve"][0]["tp"], 1)
        self.assertEqual(stats["ambiguous"], 1)

    def test_ties_and_review(self):
        xy = np.array([[0.0, 0], [90.0, 0], [100.0, 0]])
        scores = np.ones(3)
        stats = evaluate(xy, xy[:1], scores, 10.0, verify=True)
        self.assertEqual(stats["curve"][6]["tp"], 0)
        self.assertEqual(stats["review100"], {"tp": 1, "fp": 0})
        self.assertEqual(stats["curve"][7]["tp"], 1)

    def test_closed_radius_and_empty(self):
        xy = np.array([[75.0, 0], [75.001, 0]])
        ref = np.array([[0.0, 0]])
        self.assertEqual(evaluate(xy, ref, np.ones(2), 1.0)["full_tp"], 1)
        self.assertEqual(evaluate(xy[:0], ref, np.ones(0), 1.0)["full_tp"], 0)
        self.assertEqual(evaluate(xy[1:], ref, np.ones(1), 1.0)["full_tp"], 0)

    def test_random_graphs(self):
        rand = np.random.default_rng(8)
        for _ in range(20):
            xy = rand.uniform(0, 800, (200, 2))
            ref = rand.uniform(0, 800, (80, 2))
            scores = rand.integers(0, 16, len(xy))
            evaluate(xy, ref, scores, 250.0, verify=True)
            keep = suppress(xy, scores)
            self.assertFalse(cKDTree(xy[keep]).query_pairs(60))

    def test_suppressed_peak_cannot_suppress_next(self):
        xy = np.array([[0.0, 0], [50.0, 0], [100.0, 0]])
        np.testing.assert_array_equal(
            suppress(xy, np.array([3.0, 2.0, 1.0])), [1, 0, 1]
        )


class Profiles(unittest.TestCase):
    def test_hole(self):
        z = np.full((201, 201), -30.0, dtype="f4")
        z[100, 100] = np.nan
        mask, _ = mask_and_relief(z)
        self.assertFalse(mask[99:102, 99:102].any())
        self.assertEqual(mask.sum(), (201 - 2 * PAD) ** 2 - 9)
        self.assertIsNone(scan(z)[1])

    def test_original_and_fine_peaks(self):
        z = np.full((201, 201), -30.0, dtype="f4")
        z[75, 75] += 1
        z[118, 118] += 0.25
        _, (_y, x, old, X) = scan(z)
        self.assertEqual(len(x), 2)
        self.assertEqual(old.tolist(), [True, False])
        self.assertEqual(X.shape, (2, 311))
        # Constant datum shifts must not supply absolute-depth information.
        _, (_, _, _, B) = scan(z + 4)
        np.testing.assert_allclose(X, B, atol=0.001, rtol=0.001)


if __name__ == "__main__":
    unittest.main()
