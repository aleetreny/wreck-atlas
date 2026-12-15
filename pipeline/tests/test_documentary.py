import unittest

from pipeline.documentary import ads_body, documented
from pipeline.offshore import record


class DocumentaryTests(unittest.TestCase):
    def doc(self, **updates):
        args = {
            "url": "https://doi.org/10.5284/12345",
            "kind": "ADS",
            "title": "A wreck",
            "author": "Service",
            "license": "CC-BY-4.0",
            "text": "A documented passage",
        }
        return documented(**(args | updates))

    def test_index_omits_prose_and_locations(self):
        result = self.doc()
        self.assertEqual(
            set(result),
            {
                "doc_id",
                "title",
                "credit",
                "source_url",
                "license",
                "characters",
                "terms",
                "text_sha256",
                "collection",
            },
        )
        self.assertNotIn("documented passage", str(result))
        self.assertNotEqual(
            result["text_sha256"], self.doc(text="Changed")["text_sha256"]
        )

    def test_reject_wrong_licences(self):
        for v in ["Restricted", "CC-BY-SA-4.0", "PD-US", "ODbL"]:
            with self.assertRaises(ValueError):
                self.doc(license=v)
        for v in [
            "http://example.org",
            "https://example.org/?q=foo",
            "https://user@example.org",
        ]:
            with self.assertRaises(ValueError):
                self.doc(url=v)

    def test_provenance_exclusions(self):
        for k, v in [
            ("text", "Wikipedia reference"),
            ("author", ""),
            ("author", "someone@example.org"),
            ("title", "Wikimedia"),
            ("text", "all rights reserved"),
        ]:
            self.assertIsNone(self.doc(**{k: v}))

    def test_only_vessel_documentation(self):
        def info(cat, text):
            return {
                "title": {"text": "Anonymous"},
                "description": {"text": text},
                "nativeSubject": [{"prefLabel": cat}],
            }

        self.assertIsNone(ads_body(info("aircraft", "Evidence")))
        self.assertIsNone(
            ads_body(
                info(
                    "wreck",
                    "The Welsh Wreck Research Project is a volunteer effort ...",
                )
            )
        )
        self.assertEqual(ads_body(info("wreck", '"Summary: Evidence"'))[1], "Evidence")

    def test_sweden_fails_closed(self):
        data = {
            "organization": "Riksantikvarieämbetet",
            "service": "kmr_lamningar",
            "itemLabel": "Fyndplats",
        }
        with self.assertRaises(ValueError):
            record(data)
        with self.assertRaises(ValueError):
            record(dict(data, itemLabel="Fartygs-/båtlämning", license="BY-SA"))
