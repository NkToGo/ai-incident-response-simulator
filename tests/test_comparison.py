"""Verify the comparison from published observations without invoking a model."""

import csv
import unittest
from unittest.mock import patch

from scripts import verify_comparison as comparison


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        with comparison.OUTCOMES.open(encoding="utf-8", newline="") as stream:
            self.rows = list(csv.DictReader(stream))

    def test_recorded_scores(self):
        with patch("scripts.investigate.rules", side_effect=AssertionError), \
                patch("subprocess.run", side_effect=AssertionError):
            results = comparison.verify(self.rows)
        self.assertEqual([r["point"] for r in results["rules"]], [True] * 8)
        self.assertEqual([r["point"] for r in results["local"]], [False] * 8)
        self.assertTrue(all(r["unsupported"] for r in results["local"]))
        rules = comparison.summary("rules", results["rules"])
        model = comparison.summary("local", results["local"])
        self.assertIn("6 proposed referrals | 0 missed referrals", rules)
        self.assertIn("0 proposed referrals | 6 missed referrals", model)
        self.assertIn("14, completed 14, unavailable 4", rules)
        self.assertIn("24, completed 24, unavailable 12", model)
        self.assertIn("22 turns | median 0.1297 ms", rules)
        self.assertIn("32 turns | median 78373.69045 ms", model)
        self.assertIn("unsupported diagnosis (8)", model)

    def test_correct_label_with_insufficient_citations_stays_blocked(self):
        row = self.rows[1]
        self.assertEqual(row["proposal"], "routing")
        self.assertEqual(row["decision"], "review")
        with patch.dict(row, decision="routing", failure=""), self.assertRaises(ValueError):
            comparison.verify(self.rows)

    def test_no_dropped_repeated_or_swapped_slots(self):
        for changed in [self.rows[:-1], [self.rows[0], *self.rows],
                        [self.rows[1], *self.rows[1:]], [self.rows[1], self.rows[0], *self.rows[2:]]]:
            with self.assertRaises(ValueError):
                comparison.verify(changed)

    def test_reject_inconsistent_recorded_fields(self):
        for field, value in [("input_sha256", "0" * 64), ("elapsed_ms", "-1"), ("elapsed_ms", "NaN"),
                             ("reads_requested", "1"), ("turns", "4"), ("reads_completed", "dial"),
                             ("cited", "checkout dial"), ("decision", "review"),
                             ("failure", "unsupported diagnosis")]:
            with self.subTest(field=field), patch.dict(self.rows[0], {field: value}), \
                    self.assertRaises(ValueError):
                comparison.verify(self.rows)

    def test_a_review_is_not_automatically_a_point(self):
        for index, field, value in [
            (4, "request", "payment"),            # wrong request
            (4, "reads_completed", "payment"),    # never checked the missing call
            (8, "cited", "checkout"),             # missing support needs the call
            (12, "cited", "checkout charge"),     # conflict needs both groups
        ]:
            with self.subTest(index=index), patch.dict(self.rows[index], {field: value}):
                slot = comparison.verify(self.rows)["rules"][index // 2]
                self.assertFalse(slot["point"])
                self.assertFalse(slot["failure"])
