"""Fast checks. The command also verifies the actual exported files after fitting."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import h3
import numpy as np
import pandas as pd

from . import catalog, historical, models
from .io import ROOT


def record(key, **values):
    row = {
        "source": "UKHO",
        "rid": key,
        "anchor": key,
        "wreck_id": key,
        "is_anchor": True,
        "record_kind": "wreck_site",
        "sensor": "acoustic sensor",
        "source_id": key,
        "original_id": key,
        "lat": 52.0,
        "lon": -5.0,
        "coord_precision": "exact",
        "license_status": "verified_open",
        "is_primary_official": True,
        "has_exact_coords": True,
        "core_strict_open": True,
        "year_sunk": np.nan,
        "extracted_year": np.nan,
        "discovery_year": 2016,
        "cause_primary": None,
        "ppw_risk_proxy": None,
    }
    return {**row, **values}


class Checks(unittest.TestCase):
    def test_phase1b_parquet_contract(self):
        ROOT.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            linked, fields = Path(tmp) / "linked.parquet", Path(tmp) / "fields.parquet"
            d = pd.DataFrame([record("a"), record("b", year_sunk=1880)])
            d[catalog.BASE + catalog.KEYS].to_parquet(linked, index=False)
            f = pd.DataFrame(
                {
                    "rid": ["b", "a"],
                    "year_sunk": [1901, 1917],
                    "cause_primary": ["storm", "collision"],
                    "ppw_risk_proxy": [None, "fuel_reported"],
                }
            )
            f.to_parquet(fields, index=False)
            with patch.object(catalog, "input_paths", return_value=[linked, fields]):
                _, a = catalog.load_catalog(False)
                self.assertEqual(a.loc["a", "year_origin"], "extracted")
                self.assertEqual(a.loc["b", "loss"], 1880)
                self.assertEqual(a.loc["a", "cause"], "collision")
                self.assertEqual(a.loc["a", "ppw"], "fuel_reported")
                f.iloc[:1].to_parquet(fields, index=False)
                with self.assertRaises(ValueError):
                    catalog.load_catalog(False)

    def test_eras(self):
        years = pd.Series(
            [-400, 0, 500, 501, 1849, 1850, 1913, 1914, 1945, 1946, 2026, 2027, np.nan]
        )
        expected = [
            "antiquity",
            "unknown",
            "antiquity",
            "sail",
            "sail",
            "steam_industrial",
            "steam_industrial",
            "wwi_wwii",
            "wwi_wwii",
            "modern",
            "modern",
            "unknown",
            "unknown",
        ]
        self.assertEqual(catalog.era(years).fillna("unknown").tolist(), expected)

    def test_source_year_and_position_guards(self):
        d, a = catalog.prepare(
            pd.DataFrame(
                [
                    record("x", coord_precision="chart_polygon", year_sunk=1917),
                    record("y", year_sunk=2001, discovery_year=1990),
                    record("z", extracted_year=2020, discovery_year=1990),
                ]
            )
        )
        self.assertEqual(a.at["x", "population"], "approximate_site")
        self.assertEqual(a.at["x", "era"], "wwi_wwii")
        self.assertTrue(pd.isna(d.set_index("rid").at["y", "discovery_year"]))
        self.assertEqual(d.set_index("rid").at["z", "discovery_year"], 1990)

    def test_denominators(self):
        rows = [
            record("a", year_sunk=1917),
            record(
                "b",
                anchor="a",
                wreck_id="a",
                is_anchor=False,
                extracted_year=1880,
                cause_primary="storm",
                ppw_risk_proxy="tanker",
            ),
            record("c", record_kind="documentary", coord_precision="named_location"),
            record("d", record_kind="hulk"),
            record("e", record_kind="historical_event"),
            record(
                "f",
                source="OXREP",
                coord_precision="approximate",
                year_min=-200,
                year_max=100,
            ),
            record("g", lat=None),
            record("h", source="WD", cause_primary="untrusted text"),
            record(
                "i", coord_precision="polygon_centroid", year_min=1800, year_max=1900
            ),
        ]
        _, a = catalog.prepare(pd.DataFrame(rows))
        # Two linked records disagree across eras. Neither may populate the time filter.
        self.assertEqual(a.loc["a", "era"], "unknown")
        self.assertEqual(a.loc["a", "year_origin"], "conflicting")
        self.assertTrue(pd.isna(a.loc["a", "loss"]))
        self.assertEqual(a.loc["f", "era"], "antiquity")
        self.assertEqual(a.loc["i", "era"], "unknown")
        self.assertEqual(a.loc["h", "cause"], "unknown")
        counts, cube = catalog.count_layers(a, 4, [h3.latlng_to_cell(52, -5, 4)])
        self.assertEqual(
            counts.iloc[0][
                [
                    "n_obs_dedup",
                    "n_obs_raw",
                    "n_events",
                    "n_named_location",
                    "n_hulk",
                    "n_ppw",
                ]
            ].tolist(),
            [1, 2, 2, 1, 1, 1],
        )
        self.assertEqual(cube.n.sum(), 7)

    def test_extracted_year_is_response_only(self):
        rows = [
            record("a", discovery_year=2008),
            record("b", extracted_year=1917),
            record("c", original_id="a"),
            record("d", wreck_id="b", is_anchor=False, anchor="b"),
            record("e", year_sunk=2019),
        ]
        d, a = catalog.prepare(pd.DataFrame(rows))
        c = d.rename(columns={"wreck_id": "entity"}).assign(
            amended=lambda x: x.discovery_year, latest=np.nan, last_detection_year=""
        )
        train = historical.training(c, 2015)
        future, n = historical.held_out(c, train, 2015, 2019, set())
        outcomes = historical.outcomes(future, a, 2015)
        self.assertEqual(n, 1)
        self.assertEqual(train.rid.tolist(), ["a"])
        self.assertEqual(outcomes["structured"].sum(), 0)
        self.assertEqual(outcomes["with_linked_or_extracted"].sum(), 1)
        self.assertEqual(outcomes["unknown_included"].sum(), 1)
        c["extracted_year"] = 2026
        self.assertEqual(historical.training(c, 2015).rid.tolist(), ["a"])
        self.assertTrue(historical.training(c.assign(amended=2016), 2015).empty)
        # An older record amended after the cut is also evidence against
        # calling the same source ID or linked entity a new detection.
        amended = c.assign(amended=2016)
        _, n = historical.held_out(
            amended, historical.training(amended, 2015), 2015, 2019, set()
        )
        self.assertEqual(n, 1)

    def test_exclude_shared_entity(self):
        c = pd.DataFrame(
            {
                "rid": ["a", "b"],
                "entity": ["same", "same"],
                "original_id": ["1", "2"],
                "discovery_year": [1980, 2016],
                "sensor": ["acoustic sensor"] * 2,
            }
        )
        future, n = historical.held_out(c, c.iloc[:1], 2015, 2019, set())
        self.assertEqual(n, 1)
        self.assertTrue(future.empty)

    def test_empty_contrast(self):
        empty = pd.DataFrame({"h4": []})
        g = pd.DataFrame({"h3_index": ["a", "b"]})
        result = historical.evaluate(g, empty, {})
        self.assertEqual(result["status"], "not_estimable")
        self.assertIsNone(result["methods"])

    def test_dated_predictors(self):
        cols = ["ocean_area_km2", "log_dcdb_archived_2015", *historical.FEATURES]
        g = pd.DataFrame(
            [
                {
                    **dict.fromkeys(cols, 1.0),
                    "h3_index": "cell",
                    "tid26_direct_frac": 0.5,
                    "log_dcdb_archived_2020": 1,
                }
            ]
        )
        x, _ = historical.inputs(g, 2015)
        self.assertEqual(set(x.columns), {"h3_index", *cols})
        g["tid26_direct_frac"] = np.nan
        self.assertTrue(historical.inputs(g, 2015)[0].equals(x))

    def test_calibration_independence(self):
        r = np.random.default_rng(19)
        g = pd.DataFrame({"x": r.normal(size=500)})
        y = r.poisson(0.4, size=500)
        train = np.arange(500) < 400
        cal = train & (np.arange(500) >= 300)

        def predict():
            return models.bayesian(
                g, y, train, train & ~cal, cal, ["x"], np.zeros(500), None
            )

        mu, p, lo, hi, coef = predict()
        self.assertTrue(
            (lo <= hi).all() and (mu > 0).all() and ((p > 0) & (p < 1)).all()
        )
        y[~train] = 123456
        for old, new in zip((mu, p, lo, hi, coef), predict()):
            np.testing.assert_array_equal(old, new)
        with self.assertRaises(ValueError):
            models.bayesian(g, y, train, train, cal, ["x"], np.zeros(500), None)
