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
