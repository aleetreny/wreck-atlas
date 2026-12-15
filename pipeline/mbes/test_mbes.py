"""Small metric and privacy regressions, using no actual survey geometry."""

from unittest import TestCase, main

import numpy as np
import torch
from continuity import component, summarize
from extension import budgeted, context
from features import CHANNELS, sample
from gallery import profile
from terrain import radial
from train import froc, snap


class Metrics(TestCase):
    def test_duplicate_detection_is_false_alarm(self):
        d = {
            "chart": np.array([[0, 0], [500, 0]]),
            "xy": np.array([[1, 1], [1, 2], [498, 1]]),
        }
        result, hits = froc(d, np.array([0.9, 0.8, 0.5]), 1000)
        self.assertEqual(hits.tolist(), [True, False, True])
        self.assertEqual(result["curve"][0]["tp"], 1)
        self.assertEqual(result["full_fp_per_1000"], 1)
        self.assertEqual(result["full_recall"], 1)

    def test_tied_detection_cannot_be_split(self):
        d = {"chart": np.array([[0, 0]]), "xy": np.array([[2, 2], [200, 0]])}
        result, _ = froc(d, np.ones(2), 1000)
        self.assertEqual(result["curve"][0]["tp"], 0)
        self.assertEqual(result["curve"][1]["tp"], 1)

    def test_missing_area_and_empty_water(self):
        x = np.full((3, 100, 100), np.nan, dtype="f4")
        valid, rc, p = sample(x, np.random.default_rng(0))
        self.assertFalse(valid.any())
        self.assertFalse(len(rc))
        x[0, :, :] = -20
        x[0, 50, 50] = -17
        valid, rc, p = sample(x, np.random.default_rng(0))
        self.assertTrue(valid[50, 50])
        self.assertFalse(valid[5, 50])
        self.assertEqual(rc.tolist(), [[50, 50]])
        self.assertEqual(p.dtype, np.float32)
        self.assertEqual(p.shape[1], len(CHANNELS))
        self.assertEqual(float(abs(p[:, 8:]).max()), 0.0)

    def test_cap_precedes_label_access(self):
        d = {"chart": np.array([[0, 0]]), "xy": np.array([[0, 0], [900, 0]])}
        scores = np.array([0.7, 0.9])
        self.assertEqual(budgeted(d, scores, 9), {"tp": 0, "fp": 0})
        self.assertEqual(budgeted(d, scores, 10), {"tp": 0, "fp": 1})
        self.assertEqual(budgeted(d, scores, 20), {"tp": 1, "fp": 1})

    def test_context_uses_only_terrain_and_preserves_snap(self):
        t = torch.zeros((2, len(CHANNELS), 24, 24))
        t[0, 0, 12, 12] = 0.5
        t[1, 0, 12, 12] = 2.0
        old = context(t)
        t[:, 8:] = 4
        self.assertTrue(np.isfinite(old).all())
        np.testing.assert_array_equal(old, context(t))
        d = {"chart": np.array([[0, 0]]), "xy": np.array([[5, 0], [20, 0]]), "x": t}
        ix, offsets = snap(d)
        np.testing.assert_array_equal(ix, snap(d, height=radial(t)[:, 0] * 2)[0])
        self.assertEqual(offsets, [20.0])

    def test_geographic_connectivity(self):
        a = np.zeros((5, 5), bool)
        a[0:2, :] = True
        out = summarize(
            {(0, 0): component(a), (1, 0): component(a), (3, 0): component(a)}
        )
        self.assertEqual(out["pixels"], 30)
        self.assertAlmostEqual(out["largest_4_connected_projected_km2"], 20 * 16 / 1e6)

    def test_profile_encodes_missing_as_null(self):
        z = np.array([[0, 1, 2], [np.nan, 4, 5], [6, 7, 8]])
        obj = profile(z, z, 1, 1, 2, 3)
        self.assertIsNone(obj["west_east"]["elevation_m"][0])
        self.assertEqual(obj["north_south"]["step_m"], 3)
        self.assertEqual(set(obj), {"west_east", "north_south"})


if __name__ == "__main__":
    main()
