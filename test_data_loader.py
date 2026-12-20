import unittest
from data_loader import load_and_clean, summarize_rows, detect_alerts


class TestDataLoader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = load_and_clean()

    def test_normalizes_service_casing(self):
        self.assertNotIn("Payments-API", self.dataset["services"])
        self.assertIn("payments-api", self.dataset["services"])
        self.assertEqual(len(self.dataset["services"]), 8)

    def test_deduplicates_payments_row(self):
        self.assertEqual(self.dataset["raw_count"], 241)
        self.assertEqual(self.dataset["cleaned_count"], 239)
        keys = [(r["date"], r["service"], r["region"]) for r in self.dataset["rows"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_excludes_negative_cost_and_null_latency(self):
        for r in self.dataset["rows"]:
            if r["cost_usd"] is not None:
                self.assertGreaterEqual(r["cost_usd"], 0)
            if r["p95_ms"] is not None:
                self.assertGreaterEqual(r["p95_ms"], 0)
        issue_types = {i["type"] for i in self.dataset["issues"]}
        self.assertIn("negative_cost", issue_types)
        self.assertIn("null_latency", issue_types)
        self.assertIn("missing_date", issue_types)
        self.assertIn("duplicate_row", issue_types)
        self.assertIn("case_normalization", issue_types)

    def test_summary_handles_none_values(self):
        s = summarize_rows([
            {"requests": 1000, "errors": 10, "p95_ms": None, "cost_usd": 5.0},
            {"requests": 1000, "errors": 30, "p95_ms": 200.0, "cost_usd": None},
        ])
        self.assertEqual(s["total_requests"], 2000)
        self.assertEqual(s["total_errors"], 40)
        self.assertEqual(s["avg_p95_ms"], 200.0)
        self.assertEqual(s["total_cost_usd"], 5.0)
        self.assertEqual(s["error_rate_pct"], 2.0)

    def test_alerts_run_cleanly(self):
        alerts = detect_alerts(self.dataset["rows"], self.dataset["dates"])
        self.assertIsInstance(alerts, list)


if __name__ == "__main__":
    unittest.main()
