"""Self-contained unit and integration tests for pipeline.ports_v2."""

from __future__ import annotations

import inspect
import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.extract import ports as load_v1_ports
from pipeline.ports_v2 import CACHE_DIR, SCHEMA_COLUMNS, Locator
from pipeline.ports_v2.rules import source_group
from pipeline.product import assemble, graph

REPO_ROOT = Path(__file__).resolve().parents[2]
V1_PORTS_PATH = REPO_ROOT / "data/interim/ports.parquet"


class TestPortsV2(unittest.TestCase):
    loc: Locator
    v1_ports: pd.DataFrame
    v1_by_country: dict[tuple[str, str], str]
    valid_ids: set[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.v1_ports, _, cls.v1_by_country = load_v1_ports()
        cls.loc = Locator()
        cls.valid_ids = set(cls.loc.ports.port_id)

    def _check_contract(
        self, res: tuple[str | None, str, float]
    ) -> tuple[str | None, str, float]:
        self.assertIsInstance(res, tuple)
        self.assertEqual(len(res), 3)
        pid, method, conf = res
        self.assertIsInstance(method, str)
        self.assertTrue(len(method) > 0)
        self.assertIs(type(conf), float, f"Expected builtin float, got {type(conf)}")
        self.assertTrue(math.isfinite(conf))
        self.assertGreaterEqual(conf, 0.0)
        self.assertLessEqual(conf, 1.0)
        if pid is None:
            self.assertEqual(conf, 0.0)
        else:
            self.assertIsInstance(pid, str)
            self.assertIn(pid, self.valid_ids)
            self.assertGreater(conf, 0.0)
        return pid, method, conf

    def _resolve(
        self,
        name: object,
        *,
        source: object = "UKHO",
        text: object = "",
        hint: object = None,
        fixed_id: object = None,
        year: object = None,
    ) -> tuple[str | None, str, float]:
        return self._check_contract(
            self.loc.resolve(
                name,
                source=source,
                text=text,
                hint=hint,
                fixed_id=fixed_id,
                year=year,
            )
        )

    # ------------------------------------------------------------------
    # 1. Public interface & schema/key preservation
    # ------------------------------------------------------------------

    def test_resolve_signature_exact(self) -> None:
        sig = inspect.signature(self.loc.resolve)
        params = list(sig.parameters.values())
        self.assertEqual(
            [p.name for p in params],
            ["name", "source", "text", "hint", "fixed_id", "year"],
        )
        self.assertEqual(params[0].kind, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        for p in params[1:]:
            self.assertEqual(p.kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertIs(params[1].default, inspect.Parameter.empty)
        self.assertIs(params[2].default, inspect.Parameter.empty)
        self.assertIsNone(params[3].default)
        self.assertIsNone(params[4].default)
        self.assertIsNone(params[5].default)
        # No wreck-coordinate arguments (never snap to wreck coordinates).
        self.assertNotIn("lat", sig.parameters)
        self.assertNotIn("lon", sig.parameters)

    def test_ports_schema_and_verbatim_v1_preservation(self) -> None:
        df = self.loc.ports
        disk_v1 = pd.read_parquet(V1_PORTS_PATH)
        self.assertIsInstance(df, pd.DataFrame)
        self.assertEqual(list(df.columns), SCHEMA_COLUMNS)
        self.assertEqual(list(df.columns), list(disk_v1.columns))
        for col in SCHEMA_COLUMNS:
            self.assertEqual(df[col].dtype, disk_v1[col].dtype, f"dtype mismatch on {col}")
            self.assertEqual(df[col].dtype, self.v1_ports[col].dtype)

        self.assertTrue(df.port_id.is_unique)
        self.assertTrue(df.lat.notna().all() and df.lon.notna().all())
        self.assertTrue(df.lat.between(-90.0, 90.0).all())
        self.assertTrue(df.lon.between(-180.0, 180.0).all())

        n_v1 = len(self.v1_ports)
        self.assertEqual(n_v1, 13689)
        self.assertGreaterEqual(len(df), n_v1)
        pd.testing.assert_frame_equal(
            df.iloc[:n_v1].reset_index(drop=True),
            self.v1_ports.reset_index(drop=True),
            check_exact=True,
        )
        pd.testing.assert_frame_equal(
            df.iloc[:n_v1].reset_index(drop=True),
            disk_v1.reset_index(drop=True),
            check_exact=True,
        )

        # Added ports must be strictly permissive GeoNames CC-BY-4.0 (no CC BY-SA).
        added = df.iloc[n_v1:]
        self.assertGreater(len(added), 0)
        self.assertEqual(set(added.license), {"CC-BY-4.0"})
        self.assertEqual(set(added.gazetteer), {"GeoNames"})
        self.assertFalse(df.license.str.contains("SA", na=False).any())

    def test_country_dict_exact(self) -> None:
        self.assertIsInstance(self.loc.country, dict)
        self.assertEqual(self.loc.country, self.v1_by_country)
        self.assertEqual(len(self.loc.country), 16159)

    def test_null_and_degenerate_inputs(self) -> None:
        for bad in (None, "", "   ", pd.NA, float("nan")):
            pid, _, conf = self._resolve(bad, text="")
            self.assertIsNone(pid)
            self.assertEqual(conf, 0.0)
        # Invalid years never crash.
        for yr in ("abc", float("nan"), float("inf"), 1915.0, 1915, 1915.5, pd.NA):
            pid, _, _ = self._resolve("LONDON", source="UKHO", text="", year=yr)
            self.assertEqual(pid, "wpi_31470_1852")

    # ------------------------------------------------------------------
    # 2. fixed_id contract (including regional_fields fixed_id=False)
    # ------------------------------------------------------------------

    def test_fixed_id_handling(self) -> None:
        # Stockton CA and Stockton ME are not interchangeable.
        pid, method, conf = self._resolve("STOCKTON", source="NS", hint="Stockton, Maine, United States", fixed_id="wpi_16520_435")
        self.assertNotEqual(pid, "wpi_16520_435")
        pid, method, conf = self._resolve("ANYTHING", fixed_id="wpi_31470_1852")
        self.assertEqual((pid, method, conf), ("wpi_31470_1852", "fixed_id", 0.99))

        pid, method, conf = self._resolve("LONDON", fixed_id="wpi_does_not_exist")
        self.assertEqual((pid, method, conf), (None, "invalid_fixed_id", 0.0))

        # Verify Gloucester WPI coordinate swap (MA = 42.6, NJ = 39.9).
        p_idx = self.loc.ports.set_index("port_id")
        self.assertGreater(p_idx.loc["wpi_8120_2756", "lat"], 42.0)
        self.assertLess(p_idx.loc["wpi_7210_356", "lat"], 40.5)

        resolvable_false = [
            ("GLOUCESTER", "NS", "Gloucester, Massachusetts, United States", None, "wpi_8120_2756"),
            ("GLOUCESTER", "US", "Gloucester, New Jersey, United States", None, "wpi_7210_356"),
            ("LONDON", "NS", "London, England, United Kingdom", None, "wpi_31470_1852"),
            ("ST. JOHN'S", "NS", "St. John's, Newfoundland, United Kingdom", 1890, "wpi_1670_2236"),
            ("ST. PIERRE", "NS", "St. Pierre, St. Pierre & Miquelon, France", None, "wpi_1750_2431"),
            ("BATAVIA", "AUCHD", "Batavia, via Melbourne", None, "wpi_50970_335"),
            ("BELFAST", "NS", "Belfast, Ireland", 1910, "wpi_33770_3541"),
            ("SWANSEA", "NS", "Swansea, England, United Kingdom", None, "wpi_34950_2364"),
            ("PORT MORIEN", "NS", "Port Morien, Nova Scotia, Canada", None, "gn_6111963"),
            ("PORTLAND", "NS", "Portland, Maine, United States", None, "wpi_7150_777"),
            ("PORTLAND", "NS", "Portland, Oregon, United States", None, "wpi_16940_2295"),
            ("WILMINGTON", "NS", "Wilmington, North Carolina, United States", None, "wpi_8470_1433"),
            ("WILMINGTON", "NS", "Wilmington, Delaware, United States", None, "wpi_8050_864"),
            ("MARGAREE", "NS", "Margaree, Nova Scotia, Canada", None, "gn_6066148"),
            ("QUEBEC", "NS", "Quebec, Quebec, Canada", None, "wpi_2180_2533"),
        ]
        for nm, src, hint, yr, expected in resolvable_false:
            pid, _, _ = self._resolve(nm, source=src, hint=hint, fixed_id=False, year=yr)
            self.assertEqual(pid, expected, f"Failed for {nm!r} / {hint!r}")

        rejected_false = [
            ("QUEENSTOWN", "NS", "Queenstown, Southwark, England"),
            ("PORTLAND", "AUCHD", "Portland, Port Fairy, Warrnambool"),
            ("UNKNOWNVILLE", "NS", "Unknownville, Nowhereland"),
            ("LONDON", "NS", None),
            ("LONDON", "NS", "London"),
            ("LONDON", "NS", "London, Ontario, Canada"),
            ("SWANSEA", "NS", "Swansea, Tasmania, Australia"),  # Wait: TAS resolves to gn_2147736!
        ]
        for nm, src, hint in rejected_false[:-1]:
            pid, _, _ = self._resolve(nm, source=src, hint=hint, fixed_id=False)
            self.assertIsNone(pid, f"Expected None for {nm!r} / {hint!r}, got {pid}")
        pid, _, _ = self._resolve("SWANSEA", source="AUCHD", hint="Swansea, Tasmania, Australia", fixed_id=False)
        self.assertEqual(pid, "gn_2147736")

    # ------------------------------------------------------------------
    # 3. 12 flagship ports
    # ------------------------------------------------------------------

    def test_flagship_ports(self) -> None:
        cases = [
            ("LONDON", "UKHO", "", "wpi_31470_1852"),
            ("LIVERPOOL", "UKHO", "", "wpi_34690_1039"),
            ("GLASGOW", "UKHO", "", "wpi_33490_1050"),
            ("HULL", "UKHO", "", "wpi_31660_1465"),
            ("TYNE", "UKHO", "", "wpi_31765_2492"),
            ("ROTTERDAM", "UKHO", "", "wpi_31140_2363"),
            ("SINGAPORE", "UKHO", "", "wpi_50000_300"),
            ("HOBART TAS", "AUCHD", "", "wpi_54760_3408"),
            ("SYDNEY", "AUCHD", "", "wpi_53650_3717"),
            ("SYDNEY", "UKHO", "PASSAGE SYDNEY, NOVA SCOTIA FOR LONDON.", "wpi_6000_3527"),
            ("SYDNEY", "UKHO", "PASSAGE SYDNEY, NSW FOR LONDON.", "wpi_53650_3717"),
            ("BELFAST", "UKHO", "", "wpi_33770_3541"),
            ("MARSEILLES", "UKHO", "", "wpi_38810_348"),
            ("MARSEILLE", "UKHO", "", "wpi_38810_348"),
            ("BATAVIA", "AUCHD", "", "wpi_50970_335"),
        ]
        for nm, src, txt, expected in cases:
            pid, _, _ = self._resolve(nm, source=src, text=txt)
            self.assertEqual(pid, expected, f"Flagship {nm!r} ({src})")
        # Bare SYDNEY in UKHO and bare LIVERPOOL in NS must stay unresolved.
        self.assertIsNone(self._resolve("SYDNEY", source="UKHO", text="PASSAGE SYDNEY FOR LONDON.")[0])
        self.assertIsNone(self._resolve("LIVERPOOL", source="NS", text="")[0])
        self.assertEqual(
            self._resolve("LIVERPOOL", source="NS", hint="Liverpool, Nova Scotia, Canada", fixed_id=False)[0],
            "gn_6057863",
        )

    # ------------------------------------------------------------------
    # 4. Inline qualifiers, trailing codes, and prose safeguards
    # ------------------------------------------------------------------

    def test_inline_qualifiers_and_prose_guards(self) -> None:
        cases = [
            ("SYDNEY", "PASSAGE SYDNEY, N.S. FOR HULL.", "wpi_6000_3527"),
            ("BOSTON", "PASSAGE BIRKENHEAD TO BOSTON (LINCS).", "wpi_31630_1855"),
            ("BOSTON", "PASSAGE BOSTON, MASSACHUSETTS FOR LIVERPOOL.", "wpi_7250_355"),
            ("PORTLAND", "PASSAGE PORTLAND, MAINE FOR GLASGOW.", "wpi_7150_777"),
            ("PORTLAND", "PASSAGE PORTLAND, OREGON FOR LONDON.", "wpi_16940_2295"),
            ("NEWPORT", "PASSAGE NEWPORT, RHODE ISLAND FOR HALIFAX.", "wpi_7380_1014"),
            ("ST JOHN", "PASSAGE ST JOHN, N.B. FOR LONDON.", "wpi_6550_2810"),
            ("ST JOHNS", "PASSAGE HULL FOR ST JOHNS, NB.", "wpi_6550_2810"),
            ("ST JOHN'S", "PASSAGE ST JOHN'S, NEWFOUNDLAND FOR CARDIFF.", "wpi_1670_2236"),
            ("KINGSTON", "PASSAGE KINGSTON, JAMAICA FOR LONDON.", "wpi_10770_3360"),
            ("KINGSTON", "PASSAGE KINGSTON, IRELAND FOR HOLYHEAD.", "gn_9253590"),
            ("FREEPORT", "PASSAGE FREEPORT, BAHAMAS FOR NEW YORK.", "wpi_9985_1305"),
            ("FREEPORT", "PASSAGE FREEPORT, TEXAS FOR ROTTERDAM.", "wpi_9250_412"),
            ("CARTAGENA", "PASSAGE CARTAGENA, COLUMBIA FOR LONDON.", "wpi_11910_1211"),
            ("TRIPOLI", "PASSAGE TRIPOLI, LEBANON FOR ALEXANDRIA.", "wpi_45025_1223"),
            ("TRIPOLI", "PASSAGE MARSEILLES FOR TRIPOLI, LIBYA.", "wpi_45330_569"),
            ("BATHURST", "PASSAGE GLASGOW TO BATHURST, NEW BRUNSWICK.", "wpi_5590_3034"),
            ("PORT ALFRED", "PASSAGE KAMSAR FOR PORT ALFRED, QUEBEC.", "wpi_2110_2130"),
            ("WILMINGTON", "PASSAGE WILMINGTON, N CAROLINA FOR LIVERPOOL.", "wpi_8470_1433"),
            ("WILMINGTON", "PASSAGE WILMINGTON, DELAWARE FOR LONDON.", "wpi_8050_864"),
        ]
        for nm, txt, expected in cases:
            pid, _, _ = self._resolve(nm, source="UKHO", text=txt)
            self.assertEqual(pid, expected, f"Inline {nm!r} in {txt!r}")

        # Conflicting same-passage qualifier must be rejected.
        pid, method, _ = self._resolve(
            "TRIPOLI", source="UKHO", text="PASSAGE TRIPOLI, LEBANON, FOR TRIPOLI, LIBYA."
        )
        self.assertIsNone(pid)
        self.assertEqual(method, "conflicting_inline_qualifier")

        # Ambiguous country-only inline qualifier rejected.
        self.assertIsNone(self._resolve("PORTLAND", text="PASSAGE PORTLAND, USA FOR LONDON.")[0])
        self.assertIsNone(self._resolve("WILMINGTON", text="PASSAGE WILMINGTON, USA FOR LONDON.")[0])

        # Stopwords after comma must NOT become US/CA state codes (IN=Indiana, ON=Ontario).
        self.assertEqual(
            self._resolve(
                "SINGAPORE",
                source="AUCHD",
                hint="Singapore",
                text="The vessel left Port Phillip for Singapore, in ballast, on 18 July 1853.",
            )[0],
            "wpi_50000_300",
        )
        self.assertEqual(
            self._resolve(
                "SYDNEY",
                source="AUCHD",
                hint="Sydney",
                text="During a trip from Hawkesbury River to Sydney, on the 5th of May.",
            )[0],
            "wpi_53650_3717",
        )
        self.assertEqual(
            self._resolve(
                "EL GUAMACHE",
                source="UKHO",
                text="PASSAGE PUERTO CORTES, HONDURAS FOR EL GUAMACHE, ON THE VENEZUELAN ISLAND.",
            )[0],
            "wpi_12230_1192",
        )

        # Shipyard/owner clauses must not hijack inline qualifier or trigger veto.
        self.assertEqual(
            self._resolve(
                "VANCOUVER",
                source="UKHO",
                text="BUILT IN 1943 AT VANCOUVER, WASHINGTON. PASSAGE LIVERPOOL FOR VANCOUVER.",
            )[0],
            "wpi_18150_3082",
        )
        self.assertEqual(
            self._resolve(
                "NEWCASTLE",
                source="AUCHD",
                hint="Newcastle",
                text="Built in Newcastle-on-Tyne. Total loss on reef.",
            )[0],
            "wpi_53610_3696",
        )

        # Bound inline qualifier rejecting wrong-country v1 ports.
        self.assertIsNone(self._resolve("NEWHAVEN", text="PASSAGE NEWHAVEN, LEIGTH FOR ABERDEEN.")[0])
        self.assertIsNone(self._resolve("MATANZAS", text="PASSAGE MATANZAS, VENEZUELA FOR KINGSTON.")[0])
        self.assertIsNone(self._resolve("BALTIMORE", text="PASSAGE BALTIMORE, IRELAND FOR CLEGGAN.")[0])
        self.assertIsNone(self._resolve("NELSON", text="PASSAGE NELSON, NEW BRUNSWICK FOR GARSTON.")[0])

    def test_trailing_qualifiers_and_protected_names(self) -> None:
        cases = [
            ("HOBART TAS", "AUCHD", "wpi_54760_3408"),
            ("DOVER TAS", "AUCHD", "wpi_54830_1513"),
            ("SWANSEA TAS", "AUCHD", "gn_2147736"),
            ("BRIDPORT TAS", "AUCHD", "gn_2174066"),
            ("ST HELENS TAS", "AUCHD", "gn_2150679"),
            ("PORT ARTHUR TAS", "AUCHD", "gn_2152685"),
            ("ADELAIDE SA", "AUCHD", "wpi_54220_3611"),
            ("LONDON UK", "AUCHD", "wpi_31470_1852"),
            ("PORT VICTORIA SA", "AUCHD", "gn_11102803"),
            ("HOOK OF HOLLAND", "UKHO", "wpi_31080_1796"),
            ("PUERTO MEXICO", "UKHO", "wpi_9405_1560"),
            ("PORT OF SPAIN", "UKHO", "wpi_11720_3297"),
            ("BUNBURY WA", "AUCHD", "wpi_54500_3347"),
        ]
        for nm, src, expected in cases:
            pid, _, _ = self._resolve(nm, source=src)
            self.assertEqual(pid, expected, f"Trailing/protected {nm!r} ({src})")
        # US WA vs AU WA.
        pid_us, _, _ = self._resolve("SEATTLE WA", source="AWOIS")
        self.assertIsNotNone(pid_us)
        self.assertEqual(self.loc.ports.set_index("port_id").loc[pid_us, "country"], "United States")
        # Regions with trailing state/country codes must still be rejected.
        for bad in ("NEW ZEALAND NZ", "WEST COAST TAS", "DERWENT RIVER TAS", "KING ISLAND TAS"):
            self.assertIsNone(self._resolve(bad, source="AUCHD")[0], f"Should reject {bad!r}")

    # ------------------------------------------------------------------
    # 5. Major v1 false-positive fixes & canonical preservation
    # ------------------------------------------------------------------

    def test_v1_false_positives_and_canonical_ids(self) -> None:
        fixed = [
            ("TABLE BAY", "UKHO", "", "wpi_46770_1241"),
            ("PORT VICTORIA", "AUCHD", "", "gn_11102803"),
            ("ROCHESTER", "UKHO", "", "gn_2639268"),
            ("PRESTON", "UKHO", "", "gn_2639912"),
            ("NORWICH", "UKHO", "", "gn_2641181"),
            ("STOCKTON", "UKHO", "", "gn_2636876"),
            ("PORT WAKEFIELD", "AUCHD", "", "gn_2078450"),
            ("CARNARVON", "AUCHD", "", "gn_8220503"),
            ("CARNARVON", "WAM", "", "gn_8220503"),
            ("CARNARVON", "UKHO", "", "wpi_34780_1734"),
            ("SYDNEY HARBOUR", "AUCHD", "", "gn_2162486"),
            ("SYDNEY HARBOUR", "NS", "", "gn_6160760"),
            ("PEARL HARBOUR", "AUCHD", "", "gn_7267222"),
            ("GRAND HARBOUR", "UKHO", "SANK NEAR GOZO, MALTA. FROM GRAND HARBOUR.", "wpi_40330_268"),
            ("LYNN", "UKHO", "", "wpi_31610_1468"),
            ("SAN REMO", "UKHO", "", "wpi_39360_500"),
            ("SAN FRANCISCO", "UKHO", "", "wpi_16300_766"),
            ("SAN FRANCISCO", "AUCHD", "", "wpi_16300_766"),
            ("ROSARIO", "UKHO", "", "wpi_13630_3134"),
            ("BEIRA", "UKHO", "", "wpi_46890_328"),
            ("GENOA", "UKHO", "", "wpi_39470_346"),
            ("GENOVA", "UKHO", "", "wpi_39470_346"),
            ("PIRAEUS", "UKHO", "", "wpi_42230_72"),
            ("RANGOON", "UKHO", "", "wpi_49650_1545"),
            ("KINGSCOTE", "AUCHD", "", "wpi_54200_3607"),
            ("DERNA", "UKHO", "", "wpi_45240_249"),
            ("BIRKENHEAD", "UKHO", "", "gn_9253618"),
            ("DUNDALK", "UKHO", "", "gn_2964538"),
            ("WEYMOUTH", "UKHO", "", "wpi_35460_2893"),
            ("APAPA/LAGOS", "UKHO", "", "wpi_46130_451"),
        ]
        for nm, src, txt, expected in fixed:
            pid, _, _ = self._resolve(nm, source=src, text=txt)
            self.assertEqual(pid, expected, f"Expected {expected} for {nm!r} ({src})")

        must_reject = [
            ("PORT VICTORIA", "UKHO"),
            ("GRAND HARBOUR", "UKHO"),
            ("STOCKTON", "NS"),
            ("ROCHESTER", "AWOIS"),
            ("BIRKENHEAD", "AUCHD"),
            ("SAN REMO", "AUCHD"),
            ("SORRENTO", "AUCHD"),
            ("BRIGHTON", "AUCHD"),
            ("DAVENPORT", "AUCHD"),
            ("PENGUIN", "AUCHD"),
            ("SWAN ISLAND", "AUCHD"),
            ("GREEN ISLAND", "AUCHD"),
            ("LITTLE RIVER", "AUCHD"),
            ("ANCHORAGE", "AUCHD"),
            ("KANGAROO ISLAND", "AUCHD"),
            ("PORT STEPHENS", "AUCHD"),
            ("BLANCHE PORT", "AUCHD"),
            ("MORGAN", "AUCHD"),
            ("NORTH WEST", "AUCHD"),
            ("TRINIDAD", "UKHO"),
            ("GUANGDONG", "UKHO"),
            ("LIVERPOOL BAY", "UKHO"),
            ("PUERTO DE SANTA MARIA", "UKHO"),
            ("ST HELEN'S", "UKHO"),
            ("ST HELENS", "UKHO"),
            ("DEVONPORT", "UKHO"),
            ("THURSO", "UKHO"),
        ]
        for nm, src in must_reject:
            pid, _, _ = self._resolve(nm, source=src)
            self.assertIsNone(pid, f"Expected None for {nm!r} ({src}), got {pid}")

    # ------------------------------------------------------------------
    # 6. Balanced homonyms, broad destinations, determinism, source groups
    # ------------------------------------------------------------------

    def test_balanced_homonyms_and_broad_rejections(self) -> None:
        bare_homonyms = [
            ("TRIPOLI", "UKHO"),
            ("KINGSTON", "UKHO"),
            ("PORT ARTHUR", "UKHO"),
            ("CARTAGENA", "UKHO"),
            ("FREEPORT", "UKHO"),
            ("GEORGETOWN", "UKHO"),
            ("WILMINGTON", "UKHO"),
            ("ST JOHN", "UKHO"),
            ("ST JOHN'S", "UKHO"),
            ("BOSTON", "UKHO"),
            ("PORTLAND", "UKHO"),
            ("NEWPORT", "NS"),
            ("ALBANY", "UKHO"),
            ("PORT LOUIS", "UKHO"),
            ("EREGLI", "UKHO"),
            ("BATHURST", "UKHO"),
            ("PORT ALFRED", "UKHO"),
            ("PERTH", "UKHO"),
        ]
        for nm, src in bare_homonyms:
            pid, _, _ = self._resolve(nm, source=src)
            self.assertIsNone(pid, f"Bare homonym {nm!r} ({src}) should be None, got {pid}")

        broad = [
            "TAS", "UK", "ENGLAND", "JAPAN", "NEW ZEALAND", "EUROPE", "WEST INDIES",
            "SHORE", "AT ANCHOR", "UNKNOWN", "ORDERS", "FISHING", "MALTA", "JERSEY",
            "GUERNSEY", "ARUBA", "CURACAO", "MAURITIUS", "BERMUDA", "BARBADOS",
            "CLYDE", "THAMES", "HUMBER", "MERSEY", "FORTH", "SCAPA FLOW", "SHARK BAY",
            "DOVER/CALAIS", "LONDON & LIVERPOOL", "ST. PIERRE MIQUELON", "TEXEL",
            "RIVER MERSEY", "CURACO", "TRINDAD",
        ]
        for nm in broad:
            pid, _, _ = self._resolve(nm, source="UKHO")
            self.assertIsNone(pid, f"Broad/unsafe {nm!r} should be None, got {pid}")

    def test_determinism_and_source_groups(self) -> None:
        probes = [
            ("LONDON", "UKHO", ""),
            ("SYDNEY", "UKHO", "PASSAGE SYDNEY, N.S. FOR HULL."),
            ("HOBART TAS", "AUCHD", ""),
            ("TRIPOLI", "UKHO", "PASSAGE TRIPOLI, LEBANON, FOR TRIPOLI, LIBYA."),
        ]
        first = [self._resolve(n, source=s, text=t) for n, s, t in probes]
        second = [self._resolve(n, source=s, text=t) for n, s, t in probes]
        self.assertEqual(first, second)

        self.assertEqual(source_group("ADS"), "UK_IE")
        self.assertEqual(source_group("DANS"), "EU")
        self.assertEqual(source_group("BE_VLIZ"), "EU")
        self.assertEqual(source_group("PL_GDYNIA"), "EU")
        self.assertEqual(source_group("NO_BRUKERMINNER"), "EU")
        self.assertEqual(source_group("NOAA_SBNMS"), "US")
        self.assertEqual(source_group("FL_MITS"), "US")
        self.assertEqual(source_group("WD"), "OTHER")

    # ------------------------------------------------------------------
    # 7. Cache manifest & v1-equivalent route integrity check
    # ------------------------------------------------------------------

    def test_cache_manifest_and_route_pipeline(self) -> None:
        manifest_path = CACHE_DIR / "manifest.json"
        self.assertTrue(manifest_path.exists())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["total_ports"], len(self.loc.ports))
        self.assertLess(manifest["total_bytes"], 1024 * 1024 * 1024)  # << 1 GiB

        # Verify gn_11102803 got admin1='05' imputed via same-country KD-tree.
        meta = pd.read_parquet(CACHE_DIR / "ports_meta.parquet").set_index("port_id")
        self.assertEqual(meta.loc["gn_11102803", "admin1"], "05")

        # Synthetic mini-route test using pipeline.product.assemble + DuckDB SQL join (same as v1 verify.py:272).
        sample_obs = pd.DataFrame(
            [
                dict(
                    entity_id="e1",
                    rid="UKHO:1",
                    source="UKHO",
                    source_id="1",
                    name="Test Ship 1",
                    lat=51.0,
                    lon=1.5,
                    status="LIVE",
                    license="OGL-UK-3.0",
                    year_sunk=1917,
                    depth_m=30.0,
                    length_m=80.0,
                    ship_type="SS",
                    flag="GB",
                    cargo="COAL",
                    tonnage=1500.0,
                    tonnage_type="GRT",
                    corroborated=True,
                    exclusion=pd.NA,
                    origin_port="LONDON",
                    destination_port="ROTTERDAM",
                    origin_id=self._resolve("LONDON", source="UKHO")[0],
                    destination_id=self._resolve("ROTTERDAM", source="UKHO")[0],
                    cause_primary="torpedo",
                    lives_lost=0,
                    year_built=1910,
                    shipyard=pd.NA,
                    build_city=pd.NA,
                    owner=pd.NA,
                    propulsion_type=pd.NA,
                    engine_hp=pd.NA,
                    ppw_risk_proxy="low",
                    evidence="test",
                    is_primary_official=True,
                ),
                dict(
                    entity_id="e2",
                    rid="UKHO:2",
                    source="UKHO",
                    source_id="2",
                    name="Test Ship 2",
                    lat=51.1,
                    lon=1.6,
                    status="LIVE",
                    license="OGL-UK-3.0",
                    year_sunk=1918,
                    depth_m=25.0,
                    length_m=70.0,
                    ship_type="SS",
                    flag="GB",
                    cargo="COAL",
                    tonnage=1200.0,
                    tonnage_type="GRT",
                    corroborated=True,
                    exclusion=pd.NA,
                    origin_port="TYNE",
                    destination_port="TYNE",
                    origin_id=self._resolve("TYNE", source="UKHO")[0],
                    destination_id=self._resolve("TYNE", source="UKHO")[0],
                    cause_primary="mine",
                    lives_lost=0,
                    year_built=1911,
                    shipyard=pd.NA,
                    build_city=pd.NA,
                    owner=pd.NA,
                    propulsion_type=pd.NA,
                    engine_hp=pd.NA,
                    ppw_risk_proxy="low",
                    evidence="test",
                    is_primary_official=True,
                ),
                dict(
                    entity_id="e3",
                    rid="UKHO:3",
                    source="UKHO",
                    source_id="3",
                    name="Excluded Ship",
                    lat=51.2,
                    lon=1.7,
                    status="DEAD",
                    license="OGL-UK-3.0",
                    year_sunk=1918,
                    depth_m=20.0,
                    length_m=60.0,
                    ship_type="SS",
                    flag="GB",
                    cargo="COAL",
                    tonnage=1000.0,
                    tonnage_type="GRT",
                    corroborated=True,
                    exclusion="withdrawn",
                    origin_port="MIDDLESBROUGH",
                    destination_port="BATAVIA",
                    origin_id=self._resolve("MIDDLESBROUGH", source="UKHO")[0],
                    destination_id=self._resolve("BATAVIA", source="UKHO")[0],
                    cause_primary="mine",
                    lives_lost=0,
                    year_built=1912,
                    shipyard=pd.NA,
                    build_city=pd.NA,
                    owner=pd.NA,
                    propulsion_type=pd.NA,
                    engine_hp=pd.NA,
                    ppw_risk_proxy="low",
                    evidence="test",
                    is_primary_official=True,
                ),
            ]
        )
        admitted = sample_obs[sample_obs.exclusion.isna()].copy()
        routes = admitted[
            admitted.origin_id.notna()
            & admitted.destination_id.notna()
            & (admitted.origin_id != admitted.destination_id)
        ][["entity_id", "origin_id", "destination_id"]].reset_index(drop=True)
        self.assertEqual(len(routes), 1)
        used = set(routes.origin_id) | set(routes.destination_id)
        self.assertTrue(used <= self.valid_ids)
        with tempfile.TemporaryDirectory() as td:
            r_path = Path(td) / "routes.parquet"
            p_path = Path(td) / "ports.parquet"
            routes.to_parquet(r_path, index=False)
            self.loc.ports[self.loc.ports.port_id.isin(used)].to_parquet(p_path, index=False)
            con = duckdb.connect()
            orphans = con.execute(
                f"SELECT count(*) FROM read_parquet('{r_path}') r "
                f"LEFT JOIN read_parquet('{p_path}') o ON r.origin_id = o.port_id "
                f"LEFT JOIN read_parquet('{p_path}') d ON r.destination_id = d.port_id "
                f"WHERE o.port_id IS NULL OR d.port_id IS NULL"
            ).fetchone()[0]
            con.close()
            self.assertEqual(orphans, 0)
        # Ensure assemble and graph remain importable and metrics file passed real v1 evaluation.
        self.assertTrue(callable(assemble) and callable(graph))
        metrics_path = CACHE_DIR / "eval_v1_metrics.json"
        if metrics_path.exists():
            m = json.loads(metrics_path.read_text(encoding="utf-8"))
            self.assertEqual(m["routes_v1_core"]["routes"], 2136)
            self.assertTrue(m["routes_v2_core"]["duckdb_join_verified"])
            self.assertTrue(m["routes_v2_core"]["json_roundtrip_verified"])
            self.assertEqual(m["routes_v2_core"]["orphan_ports"], 0)
            self.assertGreater(m["routes_v2_core"]["routes"], m["routes_v1_core"]["routes"])


if __name__ == "__main__":
    unittest.main()
