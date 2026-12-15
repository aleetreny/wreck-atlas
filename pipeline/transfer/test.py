"""Small synthetic checks for the transfer harness."""

import unittest

import numpy as np

from pipeline.refine.profiles import PAD, mask_and_relief

from .score import features
from .trial import SPAN, Components, lookup, metrics


class Transfer(unittest.TestCase):
    def test_four_neighbours(self):
        c = Components()
        a = c.add((0, 0), np.array([[1, 1], [0, 0]], bool), 1.0)
        b = c.add((1, 0), np.array([[1, 0], [0, 1]], bool), 1.0)
        d = c.add((0, 1), np.array([[0, 0], [1, 0]], bool), 1.1)
        main, info = c.finish()
        self.assertEqual(info["pixels"], 5)
        self.assertEqual(info["largest_pixels"], 4)
        self.assertAlmostEqual(info["largest_km2"], 4.1)
        self.assertTrue(main[a[0, 0]] and main[b[0, 0]] and main[d[1, 0]])
        self.assertFalse(main[b[1, 1]] or main[0])

    def test_edges(self):
        xy = np.array([[0, SPAN], [0, 0], [SPAN, SPAN], [4, SPAN - 4]])
        labels = np.zeros(4, dtype=int)
        lookup((0, 0), xy, np.array([[1, 2], [3, 4]]), labels)
        np.testing.assert_array_equal(labels, [1, 0, 0, 4])

    def test_maximum(self):
        # First detection can match either chart. The second needs the nearer one.
        stats = metrics(
            np.array([[40.0, 0.0], [0.0, 0.0]]),
            np.array([[0.0, 0.0], [100.0, 0.0]]),
            np.array([0.9, 0.8]),
            20.0,
        )
        self.assertEqual(stats["review100"]["tp"], 2)
        self.assertEqual(stats["curve"][0]["tp"], 2)

    def test_budget_tie(self):
        stats = metrics(
            np.array([[0.0, 0.0], [500.0, 0.0]]),
            np.array([[500.0, 0.0]]),
            np.array([0.8, 0.8]),
            19.99,
        )
        self.assertEqual(stats["review100"]["tp"], 0)
        self.assertEqual(stats["review100"]["reviews"], 1)
        self.assertEqual(stats["curve"][5]["tp"], 0)
        self.assertEqual(stats["curve"][6]["tp"], 1)

    def test_descriptors(self):
        z = np.full((200, 200), -10, "f4")
        z[80, 100] = -8
        mask = mask_and_relief(z)[0][PAD:-PAD, PAD:-PAD]
        _, _, base, X, old = features(z, mask)
        self.assertEqual(base.sum(), 1)
        self.assertEqual(X.shape[1], 311)
        self.assertEqual(old.shape, (1, 168))


if __name__ == "__main__":
    unittest.main()
