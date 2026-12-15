from decimal import Decimal as D
from unittest import TestCase

from pipeline.budget import close, reserve, total
from pipeline.link import canonical, distance
from pipeline.llm import validate
from pipeline.normalize import dmm, year


class Controls(TestCase):
    def test_ledger(self):
        jobs = []
        with self.assertRaises(ValueError):
            reserve(jobs, "pilot", "A10G", 60, D(".3"), D("1.00"))
        reserve(jobs, "pilot", "A10G", 60, D(".3"), D(".9"))
        with self.assertRaises(ValueError):
            reserve(jobs, "parallel", "CPU", 60, D(".3"), D(".9"))
        close(jobs, "pilot", D(".40"), "receipt")
        reserve(jobs, "train", "L4", 5000, D(5), D("31.60"))
        close(jobs, "train", D("31.60"), "receipt")
        with self.assertRaises(ValueError):
            reserve(jobs, "next", "L4", 60, D(".3"), D(".9"))
        with self.assertRaises(ValueError):
            reserve(jobs, "next", "CPU", 60, D(3), D("3.01"))
        reserve(jobs, "last", "CPU", 60, D(".3"), D(3))
        close(jobs, "last", D(3), "receipt")
        self.assertEqual(total(jobs), D("35"))
        with self.assertRaises(ValueError):
            close(jobs, "last", D(1), "receipt")

    def test_coordinates(self):
        self.assertEqual(dmm("8 60 W"), -9.0)
        self.assertEqual(dmm("14 15 S"), -14.25)
        with self.assertRaises(ValueError):
            dmm("12 61 N")
        self.assertLess(distance(0, 179.999, 0, -179.999), 225)
        self.assertIsNone(year(-100000))
        self.assertIsNone(year("1941-45"))

    def test_unknown_names(self):
        self.assertEqual(canonical("SS BALBEC (1853)"), "BALBEC")
        self.assertIsNone(canonical("Unknown (SS)"))
        self.assertIsNone(canonical("Unnamed wreck"))

    def test_reader(self):
        t = "Built 1913. Passage CARDIFF for BREST."
        self.assertEqual(
            validate('[null,null,1913,"CARDIFF","BREST"]', t)["year_built"], 1913
        )
        for invalid in [
            "[1,2,1901,null,null]",
            '[1,2,null,"DOVER",null]',
            "[true,2,null,null,null]",
            "{}",
            "[1]",
        ]:
            with self.assertRaises(ValueError):
                validate(invalid, t)


class ReaderReceipts(TestCase):
    def test_retry_is_once_and_only_for_rejections(self):
        from pipeline.llm import RETRY_PROMPT, REV, VERSION, key
        from pipeline.reader_audit import check_response

        first = dict(revision=REV, prompt=VERSION, rejected="schema")
        retry = dict(first, retry=key(RETRY_PROMPT))
        check_response(first, "", None)
        check_response(retry, "", first)
        for row, previous in [
            (retry, None),
            (retry, retry),
            (first, first),
            (dict(first, prompt="wrong"), None),
        ]:
            with self.assertRaises(ValueError):
                check_response(row, "", previous)


class TextRegression(TestCase):
    @staticmethod
    def parse(text):
        from types import SimpleNamespace

        from pipeline.extract import extract

        return extract(
            SimpleNamespace(
                narrative=text,
                year_sunk=None,
                ship_type=None,
                cargo=None,
                tonnage=None,
                tonnage_type=None,
            )
        )

    def test_no_imputed_victims(self):
        for t in (
            "31.10.1935 LOST ON THE ROCKS.",
            "1.2.1918 LOST IN N SEA.",
            "BUILT 1918 LOST AT SEA.",
        ):
            self.assertIsNone(self.parse(t)["lives_lost"])
        self.assertEqual(self.parse("3 MEN LOST.")["lives_lost"], 3)
        self.assertEqual(self.parse("ALL HANDS SAVED.")["lives_lost"], 0)

    def test_disjoint_evidence(self):
        r = self.parse(
            "BUILT IN 1912 BY HALL, RUSSELL & CO LTD, ABERDEEN. OWNED AT TIME OF LOSS BY CROWN LTD, LONDON."
        )
        self.assertEqual(
            (r["shipyard"], r["build_city"], r["owner"]),
            ("HALL, RUSSELL & CO LTD", "ABERDEEN", "CROWN LTD"),
        )
        self.assertIsNone(
            self.parse("BUILT 1905 AND SUNK BY A GERMAN E-BOAT, WHILST EN ROUTE.")[
                "shipyard"
            ]
        )
        self.assertIsNone(
            self.parse("PASSAGE PORTSMOUTH AND DOVER FOR BREST.")["origin_port"]
        )
        self.assertEqual(
            self.parse("MASTER, 16 CREW AND 1 PASSENGER LOST.")["lives_lost"], 18
        )
        self.assertEqual(self.parse("MASTER AND TWO CREW LOST.")["lives_lost"], 3)
        self.assertIsNone(self.parse("COLLISION WITH A TANKER.")["ppw_risk_proxy"])
        self.assertEqual(
            self.parse("NO. 85; TANKER, 4820 GT; SUNK.")["ppw_risk_proxy"],
            "oil_cargo_or_tanker",
        )
        self.assertEqual(self.parse("M/V MERCURY.")["propulsion_type"], "motor")

    def test_shipyard_boundaries(self):
        r = self.parse(
            "BUILT IN 1911 BY JOHN BROWN & CO. OWNED AT TIME OF LOSS BY TEST LTD."
        )
        self.assertIsNone(r["build_city"])
        self.assertNotIn("OWNED", r["shipyard"] or "")
        r = self.parse(
            "BUILT IN 1853 BY W DENNY & BROS, DUMBARTON. PASSAGE LIVERPOOL FOR LE HAVRE. STRUCK A ROCK."
        )
        self.assertEqual((r["build_city"], r["year_built"]), ("DUMBARTON", 1853))
        self.assertEqual(
            (r["origin_port"], r["destination_port"]), ("LIVERPOOL", "LE HAVRE")
        )
        self.assertEqual(r["cause_primary"], "grounding")


class ReleaseChecks(TestCase):
    def test_layers(self):
        import pandas as pd

        from pipeline.normalize import row
        from pipeline.product import approved

        base = row("NMRW", "a", 40, -2, status="Wreck", provider=None)
        self.assertEqual(base["status"], "Wreck")
        obs = pd.DataFrame(
            [dict(base, rid="NMRW:a", anchor="NMRW:a", wreck_id="one", is_anchor=True)]
        )
        approved(obs)
        for field, value in [
            ("license", "CC-BY-SA-4.0"),
            ("license", "ODbL"),
            ("source", "MASS"),
            ("source", "candidate"),
            ("exclusion", "third_party"),
            ("provider", "www.uboat.net"),
            ("narrative", "Cited Wikipedia.org"),
            ("lat", 91),
            ("is_anchor", False),
        ]:
            with self.assertRaises(ValueError):
                approved(obs.assign(**{field: value}))

    def test_matching(self):
        import pandas as pd

        from pipeline.link import cluster, feature_table
        from pipeline.validation import metrics

        x = pd.DataFrame(
            dict(
                source=["UKHO", "AWOIS", "AWOIS"],
                source_id=["1", "2", "3"],
                rid=["UKHO:1", "AWOIS:2", "AWOIS:3"],
                lat=12.0,
                lon=21.0,
                depth_m=42.0,
                year_sunk=1942,
                name=None,
            )
        )
        ft = feature_table(x)
        self.assertEqual(int(ft.single_pos.sum()), 1)
        p = (
            ft.iloc[:1]
            .merge(ft.iloc[1:], how="cross", suffixes=("_l", "_r"))
            .assign(match_probability=0.2, gamma_nm=-1)
        )
        roots, p = cluster(ft, p)
        self.assertEqual(len(set(roots.values())), 3)
        self.assertTrue(p.rule.eq("ambiguous").all())
        self.assertAlmostEqual(metrics(6, 3, 1)["f1"], 0.75)
        self.assertIsNone(metrics(0, 0, 0)["f1"])

    def test_pressure_and_profiles(self):
        from pipeline.abyss import ships

        for vessel in ships():
            xy = vessel["schematic_outline_m"]
            self.assertEqual(xy[0], xy[-1])
            self.assertAlmostEqual(max(x for x, _ in xy), vessel["length_m"])
            self.assertAlmostEqual(
                2 * max(y for _, y in xy), vessel["beam_m"], places=3
            )

    def test_mvt(self):
        import gzip

        import mapbox_vector_tile

        from pipeline.tiles import encode

        t = mapbox_vector_tile.decode(
            gzip.decompress(encode({"tier1": [(4, 71, ("gw_test", "hydrographic"))]}))
        )
        f = t["tier1"]["features"][0]
        self.assertEqual(f["properties"]["wreck_id"], "gw_test")
        self.assertEqual(f["geometry"]["coordinates"], [4, 4096 - 71])
