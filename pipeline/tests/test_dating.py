import itertools
import unittest

import numpy as np
from sklearn.metrics import roc_auc_score

from pipeline.redteam_spatial.dating import envelope
from pipeline.redteam_spatial.dating_check import enumerate_cells


class DatingTests(unittest.TestCase):
    def test_exact_individual_label_enumeration(self):
        # Multiple outcomes in the same cell, repeated regions, tied scores and an empty cell.
        counts = np.array([3, 1, 0, 2, 1, 0])
        region = np.array([0, 0, 0, 1, 2, 2])
        a = np.array([4, 9, 4, 8, 11, 2])
        b = np.array([7, 3, 2, 6, 7, 3])
        ids = np.repeat(np.arange(len(counts)), counts)
        logdiff = np.log((a / a.sum()) / (b / b.sum()))
        rows = envelope(counts, region, a, b)
        self.assertEqual(rows[-1]["min_nats"], rows[-1]["max_nats"])
        for row in rows:
            aucs = []
            scores = []
            blocks = []
            for assigned in itertools.combinations(ids, row["events"]):
                positive = np.isin(np.arange(len(a)), assigned)
                aucs.append(roc_auc_score(positive, a) - roc_auc_score(positive, b))
                scores.append(logdiff[list(assigned)].mean())
                freqs = np.bincount(region[list(assigned)])
                blocks.append(freqs.sum() ** 2 / (freqs @ freqs))
            for k, x in [("auc", aucs), ("nats", scores)]:
                self.assertAlmostEqual(row["min_" + k], min(x))
                self.assertAlmostEqual(row["max_" + k], max(x))
            self.assertAlmostEqual(row["max_effective_blocks"], max(blocks))
            jointly = (np.array(aucs) > 1e-12) & (np.array(scores) > 1e-12)
            self.assertEqual(row["possible_gain_both"], any(jointly))
            self.assertEqual(row["certain_gain_both"], all(jointly))
        self.assertEqual(enumerate_cells(counts, region, a, b, rows), 47)
        rows[3]["max_nats"] += 0.01
        with self.assertRaises(ValueError):
            enumerate_cells(counts, region, a, b, rows)

    def test_undefined_and_wrong_shapes(self):
        self.assertEqual(envelope([0, 0], [0, 1], [0, 0], [1, 2]), [])
        with self.assertRaises(ValueError):
            envelope([0, 1], [0], [1, 2], [0, 1])
        with self.assertRaises(ValueError):
            envelope([0, -1], [1, 2], [1, 2], [0, 1])
        with self.assertRaises(ValueError):
            envelope([1, 1], [1, 2], [1, 2], [0, 1])
        with self.assertRaises(ValueError):
            envelope([1, 0], [0, 0], [np.nan, 0], [1, 2])

    def test_no_strict_win_on_ties(self):
        for row in envelope([1, 3, 0], [2, 2, 2], [0, 4, 3], [0, 4, 3]):
            self.assertFalse(row["possible_gain_both"])
            self.assertEqual(row["min_nats"], 0)
            self.assertEqual(row["max_auc"], 0)
            self.assertEqual(row["max_effective_blocks"], 1)
