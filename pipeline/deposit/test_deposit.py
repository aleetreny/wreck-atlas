import json
import tempfile
import unittest
from pathlib import Path

import h3

from .build import HERE, ORCID, TITLE, VERSION, filter_lineage, safe_name
from .spatial import polygon, section
from .study import contrast, in_window
from .verify_csv import check_hashes


class DepositChecks(unittest.TestCase):
    def test_metadata(self):
        m = json.loads((HERE / "zenodo.json").read_bytes())
        self.assertEqual(
            (m["title"], m["version"], m["creators"][0]["orcid"]),
            (TITLE, VERSION, ORCID),
        )
        self.assertEqual(m["upload_type"], "dataset")
        self.assertNotIn("doi", m)

    def test_window(self):
        for start in (1850, 1900):
            self.assertEqual(
                sum(in_window(y, "matched_38_years") for y in range(start, start + 50)),
                38,
            )
        self.assertFalse(in_window(1950, "full_50_years"))
        self.assertFalse(in_window(1849, "full_50_years"))
        self.assertTrue(in_window(1949, "full_50_years"))

    def test_unlocated(self):
        records = [
            ("WIID", 1850, False),
            ("WIID", 1850, True),
            ("WIID", None, True),
            ("OTHER", 1850, True),
        ]
        self.assertTrue(all(r["share_pct"] == 50 for r in contrast(records)))

    def test_filter(self):
        for x in ("  =TEST", "@test", "H 10.1234", "Long\nlabel", "A" * 101, None):
            self.assertIsNone(safe_name(x))
        self.assertEqual(safe_name("Tayleur"), "Tayleur")
        self.assertEqual(
            json.loads(filter_lineage('{"narrative":"a","loss_date":"b"}')),
            {"loss_date": "b"},
        )

    def test_median(self):
        self.assertEqual(section([-10, None, -8, -12]), [0, None, 2, -2])
        self.assertIsNone(section([None, None, 3]))
        self.assertIsNone(section([]))
        with self.assertRaises(ValueError):
            section([float("inf")])

    def test_dateline(self):
        g = polygon(h3.latlng_to_cell(0, 179.999, 2))
        self.assertTrue(g.is_valid)
        self.assertTrue(all(p.bounds[2] - p.bounds[0] < 6 for p in g.geoms))

    def test_corruption(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp)
            (root / "SHA256SUMS").write_text("0  file.txt\n")
            (root / "file.txt").write_text("changed")
            with self.assertRaises(ValueError):
                check_hashes(root)
