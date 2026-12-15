import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pandas as pd

from pipeline.basins import surface
from pipeline.extract import extract, port
from pipeline.llm import batches
from pipeline.official_check import catalogue
from pipeline.schema import describe, permitted
from pipeline.validation import compare


class PublicRelease(unittest.TestCase):
    def test_restricted_inventory_permissions_and_links(self):
        from pipeline.audit_release import private_modes

        with TemporaryDirectory(
            dir="data/interim" if Path("data/interim").exists() else "."
        ) as td:
            folder = Path(td)
            f = folder / "fixture"
            f.write_bytes(b"public test")
            f.chmod(0o600)
            self.assertEqual(private_modes(folder), {"directories": 1, "files": 1})
            f.chmod(0o644)
            with self.assertRaises(ValueError):
                private_modes(folder)
            f.chmod(0o600)
            (folder / "alias").symlink_to(f.name)
            with self.assertRaises(ValueError):
                private_modes(folder)

    def test_metric_ship_outlines(self):
        from pipeline.abyss import ships

        records = ships()
        self.assertEqual(len({r["name"] for r in records}), len(records))
        self.assertEqual(sum(r["record"] is not None for r in records), 1)
        previous = 0
        for r in records:
            self.assertTrue(previous < r["depth_m"] <= 6895)
            previous = r["depth_m"]
            ring = r["schematic_outline_m"]
            self.assertEqual(ring[0], ring[-1])
            x, y = zip(*ring)
            self.assertAlmostEqual(max(x) - min(x), r["length_m"], delta=0.0001)
            self.assertAlmostEqual(max(y) - min(y), r["beam_m"], delta=0.00011)
            self.assertFalse({"lat", "lon", "coordinates"} & r.keys())

    def test_json_matches_values_nulls_and_shape(self):
        from pipeline.check_ocean import compare_formats
        from pipeline.product import records, save

        with TemporaryDirectory(
            dir="data/interim" if Path("data/interim").exists() else "."
        ) as td:
            stem = Path(td) / "values"
            expected = pd.DataFrame(dict(id=["a", "b"], x=[1.234567895, None]))
            save(expected, stem.with_suffix(".parquet"))
            target = stem.with_suffix(".json")
            records(expected, target)
            compare_formats(stem)
            for bad in [
                expected.fillna(0),
                expected.iloc[::-1],
                expected.assign(x=[1.23456791, None]),
                expected.drop(columns="x"),
                expected.iloc[:1],
            ]:
                records(bad, target)
                with self.assertRaises(ValueError):
                    compare_formats(stem)

    def test_regions_are_categorical(self):
        grid = pd.DataFrame(
            dict(
                Latitude=[0.0, 1.0, 2.0],
                Longitude=[-179.95, 10.0, 20.0],
                Basin_0m=[2, 0, 1],
            )
        )
        points = pd.DataFrame(
            dict(lat=[0.0, 1.0, 2.0], lon=[179.98, 10.0, 20.0]),
            index=["west", "empty", "east"],
        )
        before = points.copy()
        surface(points, grid)
        self.assertEqual(points.loc["west", "basin"], "Pacific Ocean")
        self.assertTrue(pd.isna(points.loc["empty", "basin"]))
        self.assertEqual(points.loc["east", "woa_distance_km"], 0.0)
        pd.testing.assert_frame_equal(before, points[["lat", "lon"]])

    def test_reports_never_become_assets(self):
        item = {
            "source": "ENC",
            "source_id": "t",
            "chart_context_only": True,
            "cog": "a.tif",
            "png": "b.png",
            "profile": "a.json",
        }
        approved = permitted([item])
        self.assertNotIn("core/candidates.parquet", approved)
        self.assertNotIn("gallery/unknown.png", approved)
        for bad in [
            {"profile": "index.json"},
            {"profile": "../invalid.json"},
            {"chart_context_only": False},
        ]:
            with self.assertRaises(ValueError):
                permitted([item | bad])
        with self.assertRaises(ValueError):
            permitted([item, item])

    def test_logical_ranges(self):
        with TemporaryDirectory(
            dir="data/interim" if Path("data/interim").exists() else "."
        ) as td:
            path = Path(td) / "table.parquet"
            pd.DataFrame({"x": [1, None, -7], "s": ["a", "b", "c"]}).to_parquet(
                path, row_group_size=1
            )
            desc = describe(path)
            self.assertEqual(desc["statistics"]["x"], {"min": -7, "max": 1, "nulls": 1})
            self.assertNotIn("min", desc["statistics"]["s"])
            json.dumps(desc, allow_nan=False)

    def test_review_metrics(self):
        a = pd.DataFrame(dict(year_built=[1900.0, None], lives_lost=[0, 2]))
        b = pd.DataFrame(
            dict(
                year_built=pd.array([1900, None], dtype="Int32"), lives_lost=[0, None]
            ),
            index=[4, 5],
        )
        stats = compare(a, b, ["year_built", "lives_lost"])
        self.assertEqual(stats["year_built"]["f1"], 1)
        self.assertEqual(stats["lives_lost"]["recall"], 0.5)

    def test_reader_batches(self):
        inputs = [("a", "xxx"), ("b", "yy"), ("c", "xxxxx"), ("d", "yy")]
        grouped = list(batches(inputs, 2, max_chars=4))
        self.assertEqual([len(g) for g in grouped], [2, 1, 1])
        self.assertCountEqual([v for g in grouped for v in g], inputs)

    def test_primary_register(self):
        row = SimpleNamespace(
            narrative="Departed Newcastle for Adelaide when the storm hit.",
            origin_hint="Sydney",
            destination_hint="NA",
            cause_hint="Scuttled",
            engine_hint="DIESEL Diesel",
            structured_built=1873,
            tonnage=None,
            tonnage_type=None,
            ship_type=None,
            cargo=None,
            year_sunk=None,
        )
        r = extract(row)
        self.assertEqual(
            (r["origin_port"], r["destination_port"]), ("NEWCASTLE", "ADELAIDE")
        )
        self.assertIsNone(r["year_built"])
        self.assertEqual(catalogue(row)["year_built"], 1873)
        self.assertIsNone(catalogue(row)["destination_port"])
        self.assertIsNone(port("NA"))
        self.assertIsNone(port("THIS PORT"))

    def test_manual_review_abstentions(self):
        from unittest.mock import patch

        from pipeline import validation

        pairs = pd.DataFrame(
            {
                "sample_id": ["alpha", "beta", "gamma"],
                "unique_id_l": ["a", "b", "c"],
                "unique_id_r": ["d", "e", "f"],
                "family": ["uk_us"] * 3,
            }
        )
        predictions = pairs[["unique_id_l", "unique_id_r"]].assign(
            match_probability=[0.97, 0.99, 0.01], blind_cluster=[True, False, True]
        )
        with (
            TemporaryDirectory(
                dir="data/interim" if Path("data/interim").exists() else "."
            ) as td,
            patch.object(validation, "CHECKS", Path(td)),
        ):
            path = Path(td) / "pairs_review.jsonl"

            def write(values, kind):
                path.write_text(
                    "".join(
                        json.dumps(
                            dict(
                                sample_id=i,
                                review_type=kind,
                                reviewer="unit_test",
                                match=v,
                            )
                        )
                        + "\n"
                        for i, v in zip(pairs.sample_id, values)
                    )
                )

            write([True, False, None], "computed")
            with self.assertRaises(ValueError):
                validation.reviewed("pairs", pairs, predictions)
            write([True, "False", None], "human")
            with self.assertRaises(ValueError):
                validation.reviewed("pairs", pairs, predictions)
            write([True, False, None], "human")
            out = validation.reviewed("pairs", pairs, predictions)
            self.assertEqual(out["reviewed"], 2)
            self.assertEqual(out["unevaluable"], 1)
            self.assertEqual(out["metrics"]["splink"]["precision"], 0.5)
            self.assertEqual(out["metrics"]["hybrid"]["f1"], 1.0)
