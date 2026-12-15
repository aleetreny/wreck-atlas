from unittest import TestCase

from pipeline.gates import comparison, positive_test


class GateTests(TestCase):
    def sample(self, events, auc, ll):
        return {
            "events": events,
            "methods": {
                "xgb_poisson_naive": {"auc": 0.8, "nats_per_detection": -3.0},
                "lgcp_true": {"auc": auc, "nats_per_detection": ll},
            },
        }

    def test_no_event_is_inconclusive_even_if_scores_exist(self):
        self.assertIsNone(comparison(self.sample(0, 0.9, -1.0))["higher_on_both"])
        self.assertIsNone(comparison(self.sample(20, None, -2.0))["higher_on_both"])

    def test_one_dimension_does_not_compensate(self):
        self.assertFalse(comparison(self.sample(20, 0.9, -3.0))["higher_on_both"])
        self.assertFalse(comparison(self.sample(20, 0.7, -1.0))["higher_on_both"])
        self.assertTrue(comparison(self.sample(20, 0.9, -1.0))["higher_on_both"])

    def test_missing_cut_rejected(self):
        with self.assertRaises(ValueError):
            positive_test({"checks": []})
