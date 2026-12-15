import unittest

import numpy as np
import pandas as pd

from pipeline import link_transfer as transfer


class LinkTransferTest(unittest.TestCase):
    def setUp(self):
        self.edges = pd.DataFrame(
            {
                "q": ["a", "a", "b", "b", "c"],
                "dest": ["x", "y", "y", "z", "z"],
                "metres": [4.0, 4.0, 0.0, 16.0, 17.0],
                "match_weight": [1.0, 2.0, 3.0, 4.0, 5.0],
                "gamma_nm": [-1, 0, 1, 2, 3],
                "gamma_dep": [0, 1, 0, -1, 0],
                "gamma_yr": [-1, 1, 1, 1, 1],
            }
        )

    def test_ambiguity(self):
        x = transfer.features(self.edges)
        self.assertEqual(x.margin_q.tolist()[:2], [0.0, 0.0])
        self.assertEqual(x.unique_q.tolist(), [0.0, 0.0, 1.0, 0.0, 1.0])
        self.assertEqual(x.unique_dest.tolist(), [1.0, 0.0, 1.0, 1.0, 0.0])
        self.assertEqual(x.margin_dest.iloc[0], 5)
        self.assertAlmostEqual(x.margin_q.iloc[2], np.log(17))
        scores = pd.Series([2.0, 2.0, 3.0, 1.0, 1.0])
        picked = transfer.choose(self.edges, scores, scores.ge(0))
        self.assertEqual(picked.tolist(), [False, False, True, False, False])

    def test_no_identifiers_or_production_flags_in_model(self):
        x = transfer.features(self.edges)
        tamper = self.edges.assign(
            q="id" + self.edges.q,
            dest="another" + self.edges.dest,
            merged=True,
            official=True,
            anchor="held",
            name="UKHO 1",
            truth=True,
        )
        pd.testing.assert_frame_equal(x, transfer.features(tamper))
        model = transfer.fit(x, [0, 0, 1, 0, 1])
        np.testing.assert_allclose(
            transfer.predict(x, model), transfer.predict(x[x.columns[::-1]], model)
        )
        with self.assertRaises(ValueError):
            transfer.predict(x.assign(official=True), model)
        with self.assertRaises(ValueError):
            transfer.features(pd.concat([self.edges, self.edges]))

    def test_omission_wrong_target_and_no_target(self):
        q = pd.DataFrame({"truth": ["y", None, "z", "w"]}, index=["a", "b", "c", "d"])
        counts = transfer.counts(
            q, self.edges, pd.Series([True, False, True, False, True])
        )
        self.assertEqual(counts.tolist(), [[0, 1, 1], [0, 1, 0], [1, 0, 0], [0, 0, 1]])

    def test_purge_shared_rival_target_and_nearby_query(self):
        # Synthetic points on either side of the date line test wraparound.
        train = pd.DataFrame(
            {
                "truth": ["x", "y", "z", "v"],
                "lat": [0.0, 0.0, 0.0, 0.0],
                "lon": [-179.99, 0.0, 100.0, 2.0],
            },
            index=["a", "b", "c", "d"],
        )
        test = pd.DataFrame(
            {"truth": ["v"], "lat": [0.0], "lon": [179.99]}, index=["e"]
        )
        a = pd.DataFrame(
            {"q": ["a", "b", "c", "d"], "dest": ["x", "rival", "z", "other"]}
        )
        b = pd.DataFrame({"q": ["e"], "dest": ["rival"]})
        subset, report = transfer.separated(train, test, a, b)
        self.assertEqual(subset.index.tolist(), ["c"])
        self.assertEqual(report["removed"], 3)
        self.assertGreater(report["min_km"], 25)
