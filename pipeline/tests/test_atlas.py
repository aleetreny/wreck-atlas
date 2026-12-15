import unittest
from pathlib import Path

import pandas as pd

from pipeline import gb_links
from pipeline.extract import ports
from pipeline.schema import permitted


class References(unittest.TestCase):
    def test_no_zero_no_duplicated_crosswalk(self):
        d = pd.DataFrame(
            {
                "source": ["HED", "NMRW", "NMRW", "UKHO", "HED"],
                "rid": ["a", "b", "c", "d", "e"],
                "narrative": ["UKHO no: 0.0", None, None, None, "UKHO no: 72.0"],
                "original_id": [None, "72", "72", "72", None],
            }
        )
        self.assertEqual(gb_links.official_links(d), {"d": "GB:72", "e": "GB:72"})

    def test_reciprocal_neighbours(self):
        def nearest(a, b, c, year=1901):
            pairs = pd.DataFrame(
                dict(
                    q=["q", "q", "r"],
                    dest=["d", "e", "d"],
                    metres=[a, b, c],
                    named=[False] * 3,
                    gamma_nm=[0] * 3,
                    yr_l=[1901] * 3,
                    yr_r=[year] * 3,
                )
            )
            return gb_links.nearest_candidate(pairs).tolist()

        self.assertEqual(nearest(0, 0, 100), [False] * 3)
        self.assertEqual(nearest(0, 100, 0), [False] * 3)
        self.assertEqual(nearest(40, 120, 120), [True, False, False])
        self.assertEqual(nearest(40, 120, 119), [False] * 3)
        self.assertEqual(nearest(40, 120, 120, 1903), [False] * 3)

    def test_public_batches(self):
        item = dict(
            source="ENC",
            source_id="x",
            chart_context_only=True,
            cog="a.tif",
            png="a.png",
            profile="a.json",
        )
        self.assertIn(
            "gallery_fl/a.png", permitted([item | dict(directory="gallery_fl")])
        )
        for folder in ["interim", "gallery_fl/..", "galleryx", "../gallery"]:
            with self.assertRaises(ValueError):
                permitted([item | dict(directory=folder)])

    @unittest.skipUnless(
        Path("data/interim/gazetteer/manifest.json").is_file(),
        "Full gazetteer required",
    )
    def test_qualified_ports(self):
        gaz, world, by_country = ports()
        for name in [
            "HULL",
            "SYDNEY",
            "DUNKIRK",
            "LIVERPOOL",
            "WALES",
            "CAPE",
            "MALTA",
        ]:
            self.assertNotIn(name, world)
        ref = gaz.set_index("port_id")
        for name, country in [
            ("HULL", "Canada"),
            ("HULL", "United Kingdom"),
            ("SYDNEY", "Australia"),
        ]:
            self.assertEqual(
                ref.loc[by_country[name, country.upper()], "country"], country
            )
        self.assertEqual(ref.loc[world["NEW YORK"], "country"], "United States")
