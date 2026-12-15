"""Fabricated labels in isolated unit tests only."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import pandas as pd

from pipeline import review, validation
from pipeline.extract import FIELDS


class DoubleReviewTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patched = patch.object(validation, "CHECKS", self.root)
        patched.start()
        self.addCleanup(patched.stop)
        self.pairs = pd.DataFrame(
            {
                "sample_id": ["one", "two", "three"],
                "family": ["uk_us", "us", "uk"],
                "band": [0, 0, 1],
                "metres": [1.0, 3.0, 60.0],
                "unique_id_l": ["aa", "ab", "ac"],
                "unique_id_r": ["ba", "bb", "bc"],
            }
        )
        for side in ["l", "r"]:
            for col in [
                "name",
                "year_sunk",
                "depth_m",
                "ship_type",
                "position_quality",
                "narrative",
            ]:
                self.pairs[col + "_" + side] = None
        self.pred = self.pairs[["unique_id_l", "unique_id_r"]].assign(
            match_probability=[0.99, 0.9, 0.1], blind_cluster=[True, False, True]
        )
        self.digest = review.blind_packet(self.root, "pairs", self.pairs)

    def write(self, slot, values, **extra):
        rows = [
            {
                "sample_id": uid,
                "packet_sha256": self.digest,
                "review_type": "human",
                "reviewer": slot,
                "match": v,
                **extra,
            }
            for uid, v in zip(self.pairs.sample_id, values)
        ]
        path = self.root / f"pairs_{slot}.jsonl"
        path.write_text("".join(json.dumps(o) + "\n" for o in rows))
        return path

    def score(self):
        return validation.reviewed("pairs", self.pairs, self.pred)

    def test_dispute_does_not_resolve_itself(self):
        self.assertEqual(self.score()["status"], "missing")
        self.write("reader_a", [True, False, None])
        self.assertEqual(self.score()["status"], "second_reader_pending")
        self.write("reader_b", [False, False, None])
        self.assertEqual(self.score()["status"], "adjudication_pending")
        self.write("adjudication", [True])
        with self.assertRaises(ValueError):
            self.score()
        self.write("adjudication", [True], comment="synthetic test")
        result = self.score()
        self.assertEqual(result["status"], "insufficient_n")
        self.assertEqual(result["unevaluable"], 1)
        self.assertEqual(result["disputes"], 1)
        self.assertEqual(result["metrics"]["splink"]["f1"], 1.0)
        self.assertNotIn("synthetic test", json.dumps(result))

    def test_invalid_submission(self):
        self.write("reader_a", [False])
        for extra in [
            {"reviewer": " READER_A "},
            {"review_type": "model"},
            {"packet_sha256": "old"},
            {"sample_id": "foreign"},
            {"match": 0},
            {"score": 0.99},
        ]:
            self.write("reader_b", [True], **extra)
            with self.assertRaises(ValueError):
                self.score()
        path = self.write("reader_b", [True])
        path.write_text(path.read_text() * 2)
        with self.assertRaises(ValueError):
            self.score()
        self.write("reader_b", [True])
        self.write(
            "adjudication", [True], reviewer="reader_b", comment="synthetic test"
        )
        with self.assertRaises(ValueError):
            self.score()

    def test_blind_packet_rejects_tamper(self):
        path = next(self.root.glob("pairs_blind_*.jsonl"))
        keys = set(json.loads(path.read_text().splitlines()[0]))
        self.assertTrue(
            keys.isdisjoint(
                {
                    "family",
                    "unique_id_l",
                    "unique_id_r",
                    "band",
                    "match_probability",
                    "match",
                }
            )
        )
        path.write_text("{}\n")
        with self.assertRaises(ValueError):
            self.score()

    def test_label_schema(self):
        example = dict.fromkeys(FIELDS)
        review.check_fields(example, FIELDS)
        for change in [
            {"year_built": True},
            {"cause_primary": "invented"},
            {"lives_lost": -1},
            {"origin_port": "?"},
        ]:
            with self.assertRaises(ValueError):
                review.check_fields(example | change, FIELDS)
        with self.assertRaises(ValueError):
            json.loads(
                '{"match":false,"match":true}', object_pairs_hook=review.strict_object
            )

    def test_strata(self):
        a = pd.DataFrame(
            {"family": ["uk_us"] * 206 + ["uk"] * 150, "band": [0, 1] * 178}
        )
        self.assertEqual(review.strata_status("pairs", a, a.iloc[:300]), "sufficient_n")
        self.assertEqual(
            review.strata_status("pairs", a, a.iloc[10:]), "missing_strata"
        )
        self.assertEqual(
            review.strata_status("pairs", a, a[a.family.eq("uk_us") | a.band.eq(0)]),
            "insufficient_n",
        )

    def test_narrative_thresholds_require_each_field(self):
        # Temporary fixtures exercise the scoring code. Never written to the audit packets.
        n = 300
        packet = pd.DataFrame(
            {
                "sample_id": [f"s{i}" for i in range(n)],
                "rid": [
                    f"{['UKHO', 'AWOIS', 'HERITAGE', 'WIID'][i % 4]}:test{i}"
                    for i in range(n)
                ],
                "band": [i % 3 for i in range(n)],
                "narrative": "test only",
                "ship_type": None,
                "year_sunk": None,
                "cargo": None,
            }
        )
        digest = review.blind_packet(self.root, "narratives", packet)
        target = dict.fromkeys(FIELDS)
        target.update(
            origin_port="port a",
            destination_port="port b",
            year_built=1900,
            cause_primary="grounding",
            propulsion_type="sail",
        )
        for reader in ["reader_a", "reader_b"]:
            (self.root / f"narratives_{reader}.jsonl").write_text(
                "".join(
                    json.dumps(
                        {
                            **target,
                            "sample_id": uid,
                            "reviewer": reader,
                            "review_type": "human",
                            "packet_sha256": digest,
                        }
                    )
                    + "\n"
                    for uid in packet.sample_id
                )
            )
        estimates = pd.DataFrame([target] * n).assign(rid=packet.rid)
        with patch.object(validation, "WORK", self.root):
            estimates.to_parquet(self.root / "fields.parquet")
            scores = validation.reviewed("narratives", packet, None)
            self.assertTrue(scores["passes_numeric_thresholds"])
            estimates.loc[:50, "origin_port"] = None
            estimates.loc[:50, "cause_primary"] = "storm"
            estimates.to_parquet(self.root / "fields.parquet")
            scores = validation.reviewed("narratives", packet, None)
            self.assertEqual(scores["status"], "sufficient_n")
            self.assertFalse(scores["passes_numeric_thresholds"])
            self.assertEqual(scores["metrics"]["cause_primary"]["fp"], 51)
