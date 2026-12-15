import unittest
import xml.etree.ElementTree as ET

import pandas as pd

from pipeline import alaska as a


def fragment(page=1, row=1, **values):
    return dict(dict.fromkeys(a.COLUMNS, ""), page=page, row=row, **values)


class CasualtyTests(unittest.TestCase):
    def test_pending_line_across_three_pages(self):
        first = fragment(name="Ship A", date="1930", narrative="towed")
        last = fragment(3, 2, name="Ship B", date="1931")
        events = a.stitch(
            [
                first,
                fragment(2, narrative="back"),
                fragment(3, narrative="to port"),
                last,
            ]
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["narrative"], "towed back to port")
        meta = a.metadata(events[0])
        self.assertEqual(meta["end_page"], 3)
        self.assertEqual(meta["source_id"], "p001-r01")
        self.assertTrue(meta["recovery_mentioned"])
        self.assertFalse(a.metadata(events[1])["recovery_mentioned"])
        self.assertEqual(first["narrative"], "towed")

    def test_unsafe_merges(self):
        first = fragment(name="Ship A", date="1930")
        for part in [
            fragment(1, 2),
            fragment(3),
            fragment(609, 4, narrative="new"),
            fragment(609, 5, name="vessel"),
            fragment(2, date="1910"),
        ]:
            with self.assertRaises(ValueError):
                a.stitch([first, part])

    def test_sanitization_on_all_columns_after_join(self):
        for k in ("name", "place", "sources", "narrative", "kind"):
            first = fragment(name="A", date="1900")
            r = a.stitch([first, fragment(2, **{k: "Wikipedia"})])[0]
            self.assertEqual(a.classify(r), "third_party")
        self.assertEqual(a.classify(fragment(kind="Drilling platform")), "non_vessel")
        self.assertEqual(a.classify(fragment(kind="Tug")), "historical_event")

    def test_line_break_inside_citation(self):
        self.assertEqual(a.classify(fragment(sources="Wiki pedia")), "third_party")
        self.assertEqual(
            a.classify(fragment(narrative="at the wreck site.")), "historical_event"
        )

    def test_year_exception_is_scoped(self):
        self.assertEqual(
            a.event_year(fragment(266, 4, name="Camden", date="10/4/42")), 1942
        )
        for d in ["10/4/42", "194x", "1600", "1/1/2001", ""]:
            with self.assertRaises(ValueError):
                a.event_year(fragment(date=d))
        self.assertEqual(a.event_year(fragment(date="11/1890")), 1890)

    def test_construction_conflict(self):
        df = pd.DataFrame(
            {
                "year_built": pd.array([1911, 1910, None, 1913, None], dtype="Int32"),
                "construction": [1911, 1911, 1912, None, 1920],
                "event_year": [1914] * 5,
            }
        )
        self.assertEqual(
            a.reconcile(df).year_built.fillna(-1).tolist(), [1911, -1, 1912, 1913, -1]
        )

    def test_grid_reading_order(self):
        page = ET.fromstring(
            '<page><word xMin="42" xMax="46" yMin="13" yMax="14">1900</word><word xMin="12" xMax="13" yMin="13" yMax="14">B</word><word xMin="10" xMax="11" yMin="13" yMax="14">A</word></page>'
        )
        columns = [(10 * i, 2) for i in range(1, 10)]
        cells = a.parse(page, [([(10, 9), (20, 9)], columns)])
        self.assertEqual(cells, [fragment(date="1900", name="A B")])
        with self.assertRaises(ValueError):
            a.parse(page, [])
