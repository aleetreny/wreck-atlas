import unittest

from pipeline.wiid import ITEM, check_rights, split


def record(key, lat="0", lon="0"):
    return {"Wreck No": key, "DD_Lat": lat, "DD_Long": lon}


class IrishInventoryTest(unittest.TestCase):
    def test_full_export_preserves_only_documentary_gap(self):
        d = [record("W01", "1", "2"), record("W02")]
        self.assertEqual(list(split(d, {"W01": (1.0, 2.0)})), d[1:])

    def test_inconsistent_geography_is_not_archived(self):
        for rows in (
            [],
            [record("W01")],
            [record("W01", "1", "3")],
            [record("W01", "NaN", "2")],
            [record("W01", "1", "2"), record("W03", "5", "2")],
        ):
            with self.subTest(size=len(rows)), self.assertRaises(ValueError):
                list(split(rows, {"W01": (1.0, 2.0)}))

    def test_malformed_or_repeated_keys(self):
        for rows in (
            [record("W1"), record("W1")],
            [record("1")],
            [record("W1", None)],
            [{**record("W1"), None: ["extra"]}],
        ):
            with self.assertRaises(ValueError):
                list(split(rows, {}))

    def test_changed_rights_or_resource_rejected(self):
        original = {
            "license_id": "CC-BY-4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "organization": {
                "title": "Department of Housing, Local Government and Heritage"
            },
            "resources": [{"url": ITEM + "/data"}],
        }
        check_rights(original)
        for change in (
            {"license_id": "CC-BY-SA-4.0"},
            {"resources": []},
            {"organization": {}},
        ):
            with self.assertRaises(ValueError):
                check_rights({**original, **change})
