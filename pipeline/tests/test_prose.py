import unittest

from pipeline.prose import body


class TextTests(unittest.TestCase):
    def test_narrative_policy(self):
        self.assertEqual(
            body(
                "NS",
                "Lost. | Location: Somewhere | Lives lost: 10 | Built at: Shipyard",
            ),
            "Lost.",
        )
        self.assertEqual(
            body(
                "WAM",
                "Where lost: Reef | Region: North | Sinking: Ran aground | Deaths: 30",
            ),
            "Ran aground",
        )
        self.assertEqual(body("WAM", "Region: North | Deaths: 2"), "")
        self.assertEqual(body("HED", "UKHO no: 109"), "")
        self.assertEqual(
            body(
                "RAA",
                "För beskrivning av lämningen se Inventeringsbok under Dokument och bilder. | Tradition: Test | County: Test",
            ),
            "Test",
        )
        self.assertEqual(
            body("FHA", "Description | Municipality: X | Dating: Recent"), "Description"
        )
        self.assertEqual(
            body("ADRI", "Observations | Seabed: Rocky | Literature: Paper"),
            "Observations",
        )
        self.assertEqual(body("ZUID", "Period: Recent | Material: wood"), "")
        self.assertEqual(
            body("UKHO", "Location: A | Material: wood"), "Location: A | Material: wood"
        )
