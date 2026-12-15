"""Synthetic adversarial checks, no real or inferred candidate coordinates."""

import json
import tarfile
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from pipeline import budget
from pipeline.cloud import runner
from pipeline.cloud.language import key
from pipeline.phase1b import (
    corpus,
    daytona,
    fields,
    gallery,
    ground,
    judge,
    lineage,
    measurements,
    queues,
)


class Contract(unittest.TestCase):
    def test_training_archive(self):
        import hashlib
        import io

        import pyarrow as pa

        data = io.BytesIO()
        np.savez(
            data,
            z=np.zeros((2, 64, 64), dtype=np.float32),
            basin="US_external",
            res=np.array([2, 4]),
        )
        raw = data.getvalue()
        part = dict(file="test.npz", sha256=hashlib.sha256(raw).hexdigest(), n=2)
        encoded = len(raw).to_bytes(8, "little") + pa.compress(
            raw, codec="zstd", asbytes=True
        )
        with TemporaryDirectory() as root:
            base = Path(root).resolve()
            archive = base / "archive"
            archive.mkdir()
            origin = archive / (part["file"] + ".zst8")
            origin.write_bytes(encoded)
            with patch.object(corpus, "ARCHIVE", archive):
                self.assertEqual(corpus.inspect(part, "check")[-1], 1)
                self.assertFalse((base / "ssl").exists())
                with self.assertRaises(ValueError):
                    corpus.inspect(dict(part, sha256="0" * 64), "check")
                with self.assertRaises(ValueError):
                    corpus.inspect(dict(part, n=1), "check")
                origin.write_bytes(bytes(8) + encoded[8:])
                with self.assertRaises(ValueError):
                    corpus.inspect(part, "check")

    def test_provider_backoff(self):
        from requests import HTTPError
        from pipeline.survey_v2 import cloud
        from unittest.mock import MagicMock

        with TemporaryDirectory() as folder:
            root = Path(folder)
            for code, retry, attempts in [
                (401, None, 1),
                (403, None, 1),
                (429, "200", 1),
                (429, "15", 2),
            ]:
                response = MagicMock(
                    url="https://environment.data.gov.uk/test",
                    status_code=code,
                    headers={"Retry-After": retry} if retry else {},
                )
                response.__enter__.return_value = response
                response.raise_for_status.side_effect = HTTPError(response=response)
                with (
                    patch.object(
                        cloud.requests.Session, "get", return_value=response
                    ) as get,
                    patch.object(cloud.time, "sleep") as sleep,
                ):
                    with self.assertRaises(
                        PermissionError if code in (401, 403) else HTTPError
                    ):
                        cloud._download_file(
                            response.url,
                            root / "in.zip",
                            root,
                            64,
                            1000000,
                            max_retries=2,
                        )
                    self.assertEqual(get.call_count, attempts)
                    if attempts > 1:
                        sleep.assert_any_call(60.0)

    def test_background_only(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "survey-remaining.gz"
            rows = [{"id": i, "evaluation": True, "points": []} for i in range(7)]
            daytona.pack(file, [{"blocked": []}, *rows])
            with patch.object(daytona, "ROOT", root), patch("builtins.print"):
                daytona.split(file.name, "test", 3, 1)
            parts = sorted(root.glob("survey-daytona-*.gz"))
            self.assertEqual(len(parts), 4)
            ids = [r["id"] for p in parts for r in daytona.jobs(p)]
            self.assertEqual(sorted(ids), list(range(7)))
            for forbidden in (
                {"points": ["unknown"]},
                {"ssl": True},
                {"evaluation": False},
            ):
                daytona.pack(file, [{"blocked": []}, {**rows[0], **forbidden}])
                with self.assertRaises(ValueError):
                    daytona.jobs(file)

    def test_block_unsafe_archive_paths(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "wreck-atlas-extra-daytona-test-00.tar"
            for name in (
                "../bad",
                "/bad",
                target.stem + "/../bad",
                target.stem + "/weights.pt",
            ):
                with tarfile.open(target, "w") as archive:
                    archive.addfile(tarfile.TarInfo(name))
                with (
                    patch.object(daytona, "ROOT", root),
                    self.assertRaisesRegex(ValueError, "Invalid entry"),
                ):
                    daytona.install(target)
            self.assertEqual(list(root.iterdir()), [target])

    def test_inconsistent_credit(self):
        from pipeline.phase1b.verify import verify_credits

        rows = pd.DataFrame(
            dict(
                source=["test"] * 2,
                license=["first", "second"],
                license_raw=["a", "b"],
                license_url=[None, None],
                attribution=["A", "B"],
                license_status=["verified_open"] * 2,
            )
        )
        with TemporaryDirectory() as folder:
            root = Path(folder)
            saved = dict(
                variants=[
                    dict(license=k, terms=None, records=1, credit=[v])
                    for k, v in [("first", "A"), ("second", "B")]
                ],
                records=2,
                status=["verified_open"],
                license_raw=["a", "b"],
                license="multiple",
            )
            source = dict(sources=dict(test=saved))
            path = root / "credits.json"
            path.write_text(json.dumps(source))
            self.assertEqual(verify_credits(root, rows), 2)
            saved["license"] = "first"
            path.write_text(json.dumps(source))
            with self.assertRaisesRegex(ValueError, "licensing variants"):
                verify_credits(root, rows)

    def test_review_roles(self):
        def withheld(t, **claims):
            return list(fields.disputed_roles(t, claims))

        self.assertEqual(
            withheld(
                "The SAMPLE was lost in the same attack.", attacking_vessel="Sample"
            ),
            ["attacking_vessel"],
        )
        self.assertFalse(
            withheld(
                "The SAMPLE was lost in the same attack.", attacking_vessel="Elsewhere"
            )
        )
        self.assertEqual(withheld("All crew of 12 safe", survivors=15), ["survivors"])
        self.assertFalse(withheld("All crew of 12 safe", survivors=12))
        self.assertEqual(
            withheld(
                "Bottenventiler öppnades. Inga av torpederna fungerade.",
                cause_primary="torpedo",
            ),
            ["cause_primary"],
        )

    def test_bag_coordinate_conversion(self):
        from pyproj import CRS
        from rasterio.transform import from_origin
        from pipeline.phase1b.verify import bag_crs_error

        def declared(shift):
            original = CRS.from_proj4(
                f"+proj=utm +zone=18 +datum=NAD83 +towgs84={shift},0,0,0,0,0,0 +units=m +type=crs"
            )
            return original.to_wkt().replace(
                'PROJCRS["unknown"', 'PROJCRS["UTM-18N-Nad83"'
            )

        args = from_origin(500000, 4400000, 1, 1), (8, 8)
        self.assertLess(bag_crs_error(declared(0), 26918, *args), 0.001)
        with self.assertRaises(ValueError):
            bag_crs_error(declared(0), 26919, *args)
        # A matching zone name cannot authorize a change in geodetic position.
        with self.assertRaisesRegex(ValueError, "millimetre"):
            bag_crs_error(declared(1), 26918, *args)
        code, grid = gallery.encode_bag(declared(1), *args)
        self.assertNotEqual(grid, args[0])
        self.assertLess(bag_crs_error(declared(1), code, *args, grid), 0.001)

    def test_native_bag_windows(self):
        import rasterio
        from rasterio.windows import Window

        from pipeline.cloud.bag import read_cut

        for filename in ["H11709_MB_1m_MLLW_1of2.bag", "H12604_MB_50cm_MLLW_1of3.bag"]:
            with rasterio.open(Path("data/raw/mbes") / filename) as src:
                for x in (-73, src.width // 2, src.width - 100):
                    for y in (-45, src.height // 2, src.height - 100):
                        window = Window(x, y, 193, 193)
                        expected = src.read(
                            1,
                            window=window,
                            masked=True,
                            boundless=True,
                            out_dtype="float32",
                        ).filled(np.nan)
                        expected[(expected >= 0) | (expected < -11000)] = np.nan
                        np.testing.assert_array_equal(read_cut(src, window), expected)

    def test_ukho_compact_dates(self):
        from pipeline.ukho_dates import parse

        y, _ = parse(
            pd.Series(
                [
                    "1992",
                    " 20000229 ",
                    "19000229",
                    "20150331",
                    "20151301",
                    "",
                    "2030",
                    "0",
                ]
            )
        )
        self.assertEqual(y.fillna(-1).tolist(), [1992, 2000, -1, 2015, -1, -1, -1, -1])

    def test_composition(self):
        from pipeline.ocean_v2.composition import allocate

        cap = np.array([1.0, 2.0, 3.0])
        raw = np.array([[0.5, 0.8], [1, 12], [10, 1]])
        shares, stats = allocate(cap, raw, [2, 3])
        np.testing.assert_allclose(cap @ shares, [2, 3], rtol=1e-7)
        self.assertTrue((shares.sum(axis=1) <= 1).all())
        self.assertEqual(stats["unallocated"], 1.0)
        for bad in ([2, 5], [3, 3], [-1, 2], [np.nan, 0]):
            with self.assertRaises(ValueError):
                allocate(cap, raw, bad)

    def test_untrusted_numbers(self):
        valid = ground.valid_number
        self.assertFalse(valid("length_m", 35, "Depth 35 m."))
        self.assertFalse(valid("lives_lost", 4, "Ship lost. All 4 crew rescued."))
        self.assertFalse(valid("year_sunk", 1970, "Survey 1970: wrecked vessel."))
        self.assertFalse(valid("year_sunk", 25, "Sank in 25 m."))
        self.assertFalse(valid("year_sunk", 15, "SUNK IN 15 FMS."))
        self.assertTrue(valid("year_sunk", 572, "Vessel sank in 572."))
        self.assertTrue(valid("year_sunk", -123, "Vessel sank in 123 BC."))
        self.assertFalse(valid("year_sunk", 123, "Vessel sank in 123 BC."))
        self.assertTrue(valid("length_m", 35, "Length 35 m."))
        self.assertTrue(valid("lives_lost", 4, "Ship lost. 4 crew drowned."))
        self.assertFalse(valid("year_built", 1910, "Survey 1910."))
        self.assertTrue(valid("year_built", 1910, "Built 1910."))

    def test_model_attribution(self):
        t = "Vessel sank in 1879."
        self.assertEqual(ground.validate(dict(year_sunk=1879), t)["spans"], {})
        out = ground.validate(
            dict(year_sunk=1879, confidence=0.9, evidence="invented"), t
        )
        self.assertEqual(out["year_sunk"], 1879)
        self.assertIn(out["quote"], t)
        self.assertNotIn(
            "tonnage", ground.validate(dict(tonnage=200, confidence=0.9), t)
        )
        self.assertFalse(ground.textval("https://example.org/"))
        self.assertFalse(ground.textval("<div>Text</div>"))
        self.assertFalse(ground.textval("unknown"))

    def test_require_proper_names(self):
        self.assertFalse(ground.named_event("Heavy gale"))
        self.assertFalse(ground.named_event("Cyclone"))
        self.assertTrue(ground.named_event("Hurricane Agnes"))
        self.assertFalse(ground.named_vessel("Unidentified ship"))
        self.assertFalse(ground.named_vessel("Aircraft"))
        self.assertTrue(ground.named_vessel("RMS Example"))

    def test_admin_types(self):
        for name in (
            "Charted Wreck (ENC)",
            "Skipsfunn (Lokalitet)",
            "strandetVrak",
            "Shipwreck (Protected Monument)",
            "CRAFT",
            "hulk",
        ):
            r = SimpleNamespace(
                narrative=None,
                year_sunk=None,
                ship_type=name,
                cargo=None,
                tonnage=None,
                tonnage_type=None,
            )
            self.assertIsNone(fields.extract_row(r, {}).get("vessel_type"))
        r.ship_type = "Schooner"
        self.assertEqual(fields.extract_row(r, {})["vessel_type"], "Schooner")

    def test_route_direction(self):
        self.assertTrue(fields.directed("Passage London for Brest", "London", "Brest"))
        self.assertFalse(fields.directed("Passage London for Brest", "Brest", "London"))
        self.assertFalse(fields.directed("London for orders", "London", "orders"))
        self.assertFalse(fields.directed("Paris to Paris", "Paris", "Paris"))

    def test_conflicting_journeys(self):
        from pipeline.phase1b.catalogue import route_conflicts

        rows = pd.DataFrame(
            [
                ("one", "a", "b"),
                ("one", "b", "a"),
                ("two", "a", "b"),
                ("two", "a", "b"),
                ("two", "a", None),
                ("three", "a", "b"),
                ("three", "a", "c"),
            ],
            columns=["wreck_id", "origin_id", "destination_id"],
        )
        self.assertEqual(set(route_conflicts(rows)), {"one", "three"})
        self.assertEqual(len(route_conflicts(rows.iloc[[0, 2, 5]])), 0)

    def test_voyage_context(self):
        check = fields.directed
        self.assertFalse(
            check("Owned in Bristol. Bound for Boston", "Bristol", "Boston")
        )
        self.assertFalse(
            check("Master was Osborne, en route to Liverpool", "Osborne", "Liverpool")
        )
        self.assertFalse(
            check("Crew evacuated from Dublin to Bristol", "Dublin", "Bristol")
        )
        self.assertFalse(
            check("Sailing from Oslo to Tromsø or Bergen", "Oslo", "Tromsø")
        )
        self.assertFalse(
            check("Köpt från Göteborg till Stockholm", "Göteborg", "Stockholm")
        )
        self.assertTrue(
            check("From the Tyne and on passage to Horsens", "Tyne", "Horsens")
        )
        phrase = "London Steamship Company. Passage London to Bristol"
        self.assertEqual(check(phrase, "London", "Bristol")[0], "London to Bristol")
        self.assertFalse(
            check("Of Methil, was on passage Ghent for Dundee", "Methil", "Dundee")
        )
        for narrative, ends in [
            (
                "A sailing vessel, en route from London to Boulogne with coal.",
                ("LONDON", "BOULOGNE"),
            ),
            (
                "Lost en route from Cardiff to St. Malo with coke.",
                ("CARDIFF", "ST MALO"),
            ),
        ]:
            r = SimpleNamespace(
                narrative=narrative,
                year_sunk=None,
                ship_type=None,
                cargo=None,
                tonnage=None,
                tonnage_type=None,
            )
            f = fields.extract_row(r, {})
            self.assertEqual((f["origin_port"], f["destination_port"]), ends)

    def test_cross_segment_conflict(self):
        text = "Sank in 1879. " + ("x " * 2700) + "Sank in 1883."
        parts = list(queues.chunks(text))
        self.assertEqual(len(parts), 2)
        docs = {key(text): text}
        answers = {
            key(t): dict(year_sunk=y, confidence=0.95)
            for t, y in zip(parts, [1879, 1883], strict=True)
        }
        result = fields.proposals(answers, docs)
        self.assertNotIn("year_sunk", result[key(text)])
        with self.assertRaises(ValueError):
            fields.proposals({}, docs)

    def test_judge_not_free_text(self):
        obj = judge.checks(
            dict(
                unsupported=["yard", "no_untrusted_key"],
                missing=["year_built", "unsupported"],
            ),
            dict(shipyard="A"),
        )
        self.assertEqual(obj["unsupported"], {"shipyard"})
        self.assertEqual(obj["missing"], {"year_built"})
        self.assertEqual(obj["unsupported_unknown"], 1)
        with self.assertRaises(ValueError):
            judge.checks(dict(missing="bad", unsupported=[]), {})

    def test_precisions(self):
        d = pd.DataFrame(
            dict(
                source=["NZ_LINZ", "A"],
                coord_precision=["chart_polygon", "exact"],
                has_exact_coords=[True, True],
                discovery_year=[2008, 2012],
            )
        )
        out = measurements.calibrated(d)
        self.assertFalse(out.has_exact_coords.iloc[0])
        self.assertTrue(pd.isna(out.discovery_year.iloc[0]))
        self.assertEqual(out.source_year.iloc[0], 2008)
        self.assertEqual(out.discovery_year.iloc[1], 2012)
        self.assertTrue(d.has_exact_coords.all())

    def test_mirror_identity(self):
        d = pd.DataFrame(
            [
                dict(
                    rid=prefix + ":9",
                    source_id=prefix + ":9",
                    source="external_no_ra_kulturminner",
                    source_url="same",
                    name="abc",
                    narrative=None,
                    lat=1,
                    lon=2,
                    status="same",
                    record_kind="wreck_site",
                )
                for prefix in ["lok", "enk"]
            ]
        )
        self.assertEqual(measurements.repeats(d), {"enk:9": "lok:9"})
        d.loc[1, "narrative"] = "distinct"
        self.assertFalse(measurements.repeats(d))

    def test_json_coordinate_control(self):
        d = pd.DataFrame(dict(rid=["r"], lat=[1.25], lon=[2.5]))
        with TemporaryDirectory(dir="data/interim") as tmp:
            p = Path(tmp) / "record.json"
            p.write_text(d.to_json(orient="records"))
            self.assertEqual(lineage.json_records(p, d), 1)
            p.write_text(json.dumps([dict(rid="r", lat=1.25, lon=2.6)]))
            with self.assertRaises(ValueError):
                lineage.json_records(p, d)
            p.write_text('[{"rid":"r","lat":2,"lat":1.25,"lon":2.5}]')
            with self.assertRaises(ValueError):
                lineage.json_records(p, d)
        with self.assertRaises(ValueError):
            lineage.xy(d.assign(lon=2.6), d, "rid")

    def test_mesh(self):
        z = np.array([[0.1234, 0, 100], [np.nan, 3, 1]], dtype="f4")
        raw, params = gallery.mesh(z)
        pixels = np.frombuffer(raw, dtype="<i2").reshape(z.shape)
        ok = pixels != params["nodata"]
        self.assertTrue(np.array_equal(ok, np.isfinite(z)))
        self.assertTrue(
            np.allclose(
                pixels[ok].astype(float) * params["scale_m"] + params["offset_m"],
                z[ok],
                atol=0.51 * params["scale_m"],
            )
        )

    def test_delayed_invoices(self):
        from datetime import datetime, timedelta, timezone

        t = datetime.now(timezone.utc)
        jobs = [
            dict(
                stage="ssl",
                hardware="H100",
                reserved_usd="1.30",
                actual_usd="0.55",
                success=False,
                ended=t.isoformat(),
            )
        ]
        self.assertEqual(runner.late_charges(jobs, t), Decimal(".75"))
        self.assertEqual(runner.late_charges(jobs, t + timedelta(minutes=11)), 0)
        self.assertTrue(
            runner.usable(
                dict(
                    shards=52,
                    device="cuda",
                    steps_this_call=4,
                    samples=1024,
                    call_s=28,
                    weights_sha256="a" * 64,
                )
            )
        )

    def test_guard(self):
        self.assertFalse(runner.usable({"rows": 1, "accepted": 0}))
        self.assertFalse(runner.usable({"step": 0, "completed": False}))
        self.assertFalse(
            runner.usable({"processed": 4, "failed": 0, "charts": 0, "ssl": 0})
        )
        self.assertTrue(runner.usable({"rows": 5, "accepted": 4, "seconds": 33}))
        jobs = [dict(job="test", actual_usd="32.50")]
        with self.assertRaises(ValueError):
            budget.reserve(jobs, "next", "H100", 60, Decimal(".10"), Decimal(".20"))
        with self.assertRaises(ValueError):
            budget.reserve(jobs, "next", "CPU", 60, Decimal("1"), Decimal("2.51"))
        budget.reserve(jobs, "next", "CPU", 60, Decimal(".1"), Decimal(".3"))
        with self.assertRaises(ValueError):
            budget.reserve(jobs, "next2", "CPU", 60, Decimal(".1"), Decimal(".3"))
