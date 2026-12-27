"""Regression checks for the fixed, simulated checkout incident."""

import hashlib
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_case, verify_source


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.facts, self.orders = verify_case.load_case()
        self.address = self.facts["configured_address"]

    def investigate(self, order, **options):
        return verify_case.investigate(order, self.address, **options)

    def test_examples_follow_the_published_source_facts(self):
        self.assertEqual(self.facts["revision"], verify_source.REVISION)
        self.assertEqual(self.address, "payment:50051")
        self.assertEqual(self.facts["logged_field"], "server.address")
        self.assertEqual(self.facts["checkout_failure"], "failed to charge card")
        self.assertEqual(set(self.orders), {"A", "B", "C"})
        self.assertEqual(len({o["attempt"] for o in self.orders.values()}), 3)
        for order in self.orders.values():
            self.assertEqual(order["server.address"], self.address)
        self.assertEqual(self.orders["A"]["connection"]["target"],
                         self.facts["paymentUnreachable"]["alternate_address"])
        self.assertEqual(self.orders["B"]["payment"]["error"],
                         self.facts["paymentFailure"]["error"])

    def test_log_alone_never_selects_a_cause(self):
        results = {self.investigate(o, log_only=True) for o in self.orders.values()}
        self.assertEqual(len(results), 1)
        self.assertEqual(results.pop()[0], "Review")

    def test_failed_lookup_conflicts_with_the_logged_destination(self):
        decision, reason = self.investigate(self.orders["A"])
        self.assertEqual(decision, "Check routing")
        self.assertIn("badAddress:50051", reason)
        self.assertIn("payment:50051", reason)

    def test_payment_error_after_successful_connection(self):
        decision, reason = self.investigate(self.orders["B"])
        self.assertEqual(decision, "Check payment handling")
        self.assertIn("Invalid token", reason)

    def test_absence_of_a_payment_record_proves_neither_cause(self):
        order = self.orders["C"]
        self.assertIsNone(order["payment"])
        self.assertIsNone(order["connection"])
        decision, reason = self.investigate(order)
        self.assertEqual(decision, "Review")
        self.assertIn("trace", reason)

    def test_never_join_different_attempts(self):
        for part in ("connection", "payment"):
            order = self.orders["B"]
            with self.subTest(part=part):
                changed = {**order, part: {**order[part], "attempt": "other"}}
                self.assertEqual(self.investigate(changed)[0], "Review")

    def test_unknown_attempt_or_deployment(self):
        order = self.orders["A"]
        for change in ({"attempt": None}, {"attempt": ""}, {"server.address": "elsewhere"}):
            self.assertEqual(self.investigate({**order, **change})[0], "Review")

    def test_connection_and_payment_conflict(self):
        order = self.orders["A"]
        order["payment"] = {"attempt": order["attempt"], "error": "Invalid token"}
        decision, reason = self.investigate(order)
        self.assertEqual(decision, "Review")
        self.assertIn("conflicts", reason)

    def test_evidence_combinations(self):
        # Only two combinations support a specific next check.
        expected = {
            ("other:443", "lookup failed", "absent"): "Check routing",
            (self.address, "connected", "error"): "Check payment handling",
        }
        payments = {
            "absent": None,
            "empty": {"attempt": "test", "error": " "},
            "error": {"attempt": "test", "error": "Service error"},
        }
        targets = [self.address, "other:443", None, ""]
        outcomes = ["connected", "lookup failed", None, "timeout"]
        for target, result, event in product(targets, outcomes, payments):
            with self.subTest(target=target, result=result, event=event):
                order = {
                    "attempt": "test",
                    "server.address": self.address,
                    "connection": {"attempt": "test", "target": target, "result": result},
                    "payment": payments[event],
                }
                choice = expected.get((target, result, event), "Review")
                self.assertEqual(self.investigate(order)[0], choice)
                self.assertEqual(self.investigate(order, log_only=True)[0], "Review")

    def test_cli_shows_only_the_selected_evidence(self):
        script = Path(verify_case.__file__).resolve()
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, str(script), "--order", "B", "--log-only"],
                cwd=folder, capture_output=True, text=True, check=True,
            )
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertIn("Order B", result.stdout)
        self.assertIn("Review", result.stdout)
        self.assertNotIn("Order A", result.stdout)
        self.assertNotIn("Order C", result.stdout)
        self.assertNotIn("Invalid token", result.stdout)
        self.assertNotIn("demo-102", result.stdout)

    def test_detailed_view_keeps_the_attempt_ids_visible(self):
        text = verify_case.report(self.facts, self.orders, selected="B")
        self.assertEqual(text.count("demo-102"), 3)
        self.assertIn("result=connected", text)
        self.assertIn("error=Invalid token", text)
        self.assertIn("Check payment handling", text)

    def test_crlf_checkout_matches_lf_source(self):
        digest = hashlib.sha256(b"first\nsecond\n").hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with patch.dict(verify_source.SHA256, {"sample": digest}):
                for ending in (b"\n", b"\r\n"):
                    (path / "sample").write_bytes(ending.join([b"first", b"second", b""]))
                    self.assertEqual(verify_source.read_pinned(path, "sample"), "first\nsecond\n")

    def test_modified_source_rejected_before_parsing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / ".env").write_bytes(b"unexpected contents")
            with self.assertRaisesRegex(ValueError, "differs from the pinned file"):
                verify_source.verify(path)


if __name__ == "__main__":
    unittest.main()
