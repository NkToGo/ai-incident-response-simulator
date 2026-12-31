"""Exercise the recorded comparison checks without performing an investigation."""

from copy import deepcopy
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.agent import verify_results as results
from scripts.agent.investigate import load_request
from scripts.agent.verify_scoring import examples


class RecordedResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = results.verify_public()
        cls.record = json.loads(results.RESULTS.read_bytes())

    def test_public_accounting_needs_no_model_or_reserved_files(self):
        with patch.object(results, "read_pair", side_effect=AssertionError), \
                patch("subprocess.run", side_effect=AssertionError):
            summary = results.verify(self.record, self.manifest)
        self.assertEqual(len(self.record["slots"]), 20)
        self.assertEqual(summary["rules"]["point"], 10)
        self.assertEqual(summary["local"]["point"], 1)
        self.assertEqual(summary["both_correct"], [9])
        self.assertEqual(summary["local"]["turns"], 49)

    def test_missing_extra_or_reordered_slots_fail(self):
        rows = self.record["slots"]
        for invalid in (rows[:-1], [*rows, rows[-1]], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                results.verify({**self.record, "slots": invalid}, self.manifest)

    def test_changed_evidence_budget_or_failure_credit_fails(self):
        for change in ({"input_sha256": "0" * 64}, {"reference_sha256": "0" * 64},
                       {"reads_completed": [2, 2]}, {"reads_requested": 0}, {"turns": 0},
                       {"elapsed_ms": float("nan")}, {"elapsed_ms": -1},
                       {"point": 1}, {"decision": "no_alert"}, {"state": "completed"}):
            record = deepcopy(self.record)
            record["slots"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                results.verify(record, self.manifest)

    def test_published_totals_must_follow_rows(self):
        record = deepcopy(self.record)
        record["summary"]["local"]["median_ms"] = 0
        with self.assertRaisesRegex(ValueError, "Totals"):
            results.verify(record, self.manifest)

    def test_rescoring_checks_citations_and_reference_using_a_known_example(self):
        case, view, expected = next(examples())
        source = (*load_request(case, view), expected)
        row = {"method": "rules", "inspections": [2, 4], "records_examined": 2,
               "unavailable": [], "proposal": expected.copy(), "decision": "no_alert",
               "point": 1, "failure": None, "unsupported": False, "false_alarm": False,
               "missed_fault": False, "missed_referral": False, "unnecessary_referral": False}
        results.rescore(row, source)
        with self.assertRaisesRegex(ValueError, "score"):
            results.rescore(row, (*source[:2], {**expected, "cite": [5]}))
        with self.assertRaisesRegex(ValueError, "release"):
            results.rescore({**row, "inspections": [2]}, source)
        row["proposal"]["cite"] = [1, 3]
        with self.assertRaisesRegex(ValueError, "release"):
            results.rescore(row, source)

    def test_cli_separates_public_verification_and_evidence_replay(self):
        command = [sys.executable, "-m", "scripts.agent.verify_results"]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertIn("Reserved evidence was not checked", run.stdout)
        self.assertIn("No investigations or model calls", run.stdout)
        with tempfile.TemporaryDirectory() as empty:
            invalid = subprocess.run([*command, "--bundle", empty], capture_output=True, text=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertNotIn(empty, invalid.stderr)
            self.assertFalse(invalid.stdout)
