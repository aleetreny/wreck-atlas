import tempfile
from unittest import TestCase

import h3
import numpy as np
import pandas as pd

from pipeline.spatial.build_h3_grid import assign_spatial_blocks
from pipeline.spatial.native_grid import disk_mask, load_kernel, wet_components
from pipeline.spatial.validate_spatial import (
    buffered_training,
    nb2_loglik_per_cell,
    presence_prob,
    randomized_pit_metrics,
    train_dispersion,
)
from pipeline.temporal import training


class SpatialTests(TestCase):
    def test_dispersion_ignores_outcomes_and_predictions_outside_training(self):
        y = np.array([0, 0, 1, 1, 8, 10])
        mu = np.array([0.1, 2.0, 1.0, 2.0, 1.0, 1.0])
        tr = np.arange(len(y)) < 5
        before = train_dispersion(y, mu, tr)
        self.assertTrue(0 < before < np.inf)
        y[~tr] = 150000
        mu[~tr] = 0.00001
        self.assertEqual(before, train_dispersion(y, mu, tr))

    def test_wind_is_descriptive_and_requires_complete_coverage(self):
        from pipeline.spatial.context import WIND_FEATURES, validate_wind
        from pipeline.spatial.models_lgcp import HAZARD_FEATURES_CORE
        from pipeline.temporal import EXPOSURE

        self.assertFalse(set(EXPOSURE) & set(WIND_FEATURES))
        self.assertTrue(set(WIND_FEATURES).issubset(HAZARD_FEATURES_CORE))
        d = pd.DataFrame([[12, 0], [22, 0.1]], columns=WIND_FEATURES)
        validate_wind(d)
        for p99, freq in [(np.nan, 0), (-1, 0), (14, 1.5), (20, None)]:
            with self.assertRaises(ValueError):
                validate_wind(
                    pd.DataFrame([[p99, freq]], columns=WIND_FEATURES, dtype=float)
                )

    def test_reef_support_is_not_a_zero_observation(self):
        from pipeline.spatial.context import REEF_FEATURES
        from pipeline.spatial.models_lgcp import Standardizer

        d = pd.DataFrame(
            dict(
                aca_in_mapped_region=[True, True, True, False],
                reef_mapped_area_frac=[0.0, 0.4, 0.8, np.nan],
            )
        )
        sc = Standardizer(REEF_FEATURES).fit(d, np.array([True, True, False, True]))
        self.assertAlmostEqual(sc.mean_[1], 0.2)
        self.assertEqual(sc.transform(d)[3, 1], 0)
        self.assertLess(sc.transform(d)[0, 1], 0)
        with self.assertRaises(ValueError):
            sc.transform(d.fillna(0))
        with self.assertRaises(ValueError):
            Standardizer(["reef_mapped_area_frac"]).fit(d).transform(d)
        from pipeline.temporal import EXPOSURE

        self.assertFalse(set(EXPOSURE) & set(REEF_FEATURES))

    def test_wrap_and_diagonal_connectivity(self):
        z = np.ones((12, 12), dtype="i2")
        z[:6, -1] = -10
        z[6:, 0] = -5
        z[7:10, 6] = -12
        for stride in (3, 4, 6, 12):
            keep = wet_components(z, stride)
            result = np.vstack(
                [
                    disk_mask(z[i : i + stride], lookup)
                    for i, lookup in zip(range(0, len(z), stride), keep, strict=True)
                ]
            )
            self.assertEqual(result.sum(), 12)
            self.assertFalse(result[:, 6].any())
            self.assertTrue(result[:6, -1].all())
            self.assertTrue(result[6:, 0].all())

    def test_pixel_membership_and_dry_support(self):
        # Dry and wet rows straddle H3 boundaries. Compare separately with h3-py.
        y = 64.125 + np.arange(48) / 240
        x = -20.25 + np.arange(72) / 240
        i, j = np.indices((len(y), len(x)))
        z = (i - 16).astype("i2")
        old = np.full_like(z, 70)
        tid = np.where(j % 3, 11, 40).astype("i2")
        slope = np.full_like(z, 7, dtype="f4")
        rough = np.full((4, 6), 2, dtype="f4")
        with tempfile.TemporaryDirectory(dir="data/interim") as temp:
            f = load_kernel(temp)
            result = f((y, x, z < 0, z, tid, old, slope, rough))
        for r in [4, 5]:
            ids = [h3.str_to_int(h3.latlng_to_cell(a, b, r)) for a in y for b in x]
            w = np.cos(np.deg2rad(y[i]))
            frame = pd.DataFrame(
                dict(
                    key=ids,
                    total_weight=w.ravel(),
                    n_pix=1,
                    n_ocean=(z < 0).ravel(),
                    wet_weight=(w * (z < 0)).ravel(),
                    sum_depth=(-w * z * (z < 0)).ravel(),
                    tid_new_mbes_19_26=(w * (z < 0) * (tid == 11)).ravel(),
                )
            )
            ref = frame.groupby("key").sum()
            np.testing.assert_allclose(
                result.loc[ref.index, ref.columns], ref, rtol=1e-10
            )
            self.assertTrue((ref.n_ocean.between(1, ref.n_pix - 1)).any())

    def test_shared_partitions(self):
        c = [h3.latlng_to_cell(20, k, 4) for k in range(-100, 100, 4)]
        labels, folds = assign_spatial_blocks(c)
        _, others = assign_spatial_blocks(c[1::3])
        np.testing.assert_array_equal(others, folds[1::3])
        self.assertEqual(len(labels), len(c))

    def test_spatial_exclusion(self):
        df = pd.DataFrame(dict(lat=[0.0, 0.0, 0.0], lon=[179.9, -179.9, 1.0]))
        train, d = buffered_training(df, np.array([True, False, False]))
        self.assertEqual(d["n_buffer"], 1)
        self.assertEqual(train.tolist(), [False, False, True])

    def test_training_years(self):
        c = pd.DataFrame(
            dict(
                discovery_year=[2000, 2000, 2000, 1999],
                year_sunk=[1900, 1900, 2001, None],
                amended=[2005, 2019, 2001, 2013],
                last_detection_year=["2005", "2001", "", "2015"],
                latest=[2005, 2001, None, 2015],
            )
        )
        self.assertEqual(training(c, 2015).tolist(), [True, False, False, False])

    def test_dispersion_from_training_fold(self):
        y = np.array([0.0, 4.0, 5.0])
        mu = np.array([0.1, 0.5, 4.0])
        phi = np.array([0.2, 3.0, 1.1])
        target = np.mean(
            [
                nb2_loglik_per_cell(y[i : i + 1], mu[i : i + 1], v)
                for i, v in enumerate(phi)
            ]
        )
        self.assertAlmostEqual(nb2_loglik_per_cell(y, mu, phi), target)
        np.testing.assert_allclose(
            presence_prob(mu, phi), [presence_prob(u, v) for u, v in zip(mu, phi)]
        )
        self.assertTrue(np.isfinite(randomized_pit_metrics(y, mu, phi)["pit_mean_all"]))
