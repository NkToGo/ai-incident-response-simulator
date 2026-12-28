"""Verify the comparison and its limits using the three recorded orders."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import verify_baseline, verify_case, verify_incident


class IncidentTests(unittest.TestCase):
    def setUp(self):
        self.control = json.loads(verify_baseline.EXAMPLE.read_bytes())
        self.failed = json.loads(verify_incident.EXAMPLE.read_bytes())
        self.payment = json.loads(verify_incident.PAYMENT.read_bytes())

    def test_compare_separate_orders(self):
        facts, _ = verify_case.load_case()
        self.assertEqual(verify_incident.CONFIGURED, facts["configured_address"])
        message = verify_incident.report(self.failed, self.control)
        self.assertIn("Payment received Charge", message)
        self.assertIn("Check routing", message)
        self.assertIn("badAddress:50051", message)
        self.assertIn("payment:50051", message)

    def test_log_only_does_not_consult_the_trace_or_the_control(self):
        partial = {"log": self.failed["log"]}
        message = verify_incident.report(partial, log_only=True)
        self.assertEqual(message, verify_incident.report(self.failed, log_only=True))
        self.assertIn("Review", message)
        self.assertNotIn("badAddress", message)
        self.assertNotIn("Check routing", message)
        with self.assertRaises(ValueError):
            verify_incident.report(partial, self.control)

    def test_another_observed_host_works_without_a_fault_name_or_fixed_port(self):
        self.failed["dial"]["target"] = "elsewhere:443"
        self.failed["spans"][1]["lookup_failed"] = "elsewhere"
        message = verify_incident.report(self.failed, self.control)
        self.assertIn("elsewhere:443", message)
        self.assertNotIn("badAddress", message)

    def test_missing_fields_cannot_produce_a_finding(self):
        def check(record):
            for key, value in list(record.items()):
                with self.subTest(key=key), patch.dict(record), self.assertRaises(ValueError):
                    del record[key]
                    verify_incident.verify(recording)
                if isinstance(value, dict):
                    check(value)
                elif isinstance(value, list):
                    for row in value:
                        check(row)

        for recording in (self.failed, self.payment):
            check(recording)

    def test_same_alert_but_different_findings_in_either_order(self):
        self.assertEqual(verify_incident.report(self.payment, log_only=True),
                         verify_incident.report(self.failed, log_only=True))
        for pair in ([self.failed, self.payment], [self.payment, self.failed]):
            message = verify_incident.compare(pair, self.control)
            self.assertEqual(message.count("Check routing"), 1)
            self.assertEqual(message.count("Check payment handling"), 1)
            self.assertEqual(message.count("Charge request received"), 1)
            self.assertIn(self.payment["spans"][3]["span"], message)
            self.assertIn("Invalid token", message)
            self.assertLess(message.index(pair[0]["receipt"]["trace"]),
                            message.index(pair[1]["receipt"]["trace"]))
        with self.assertRaisesRegex(ValueError, "separate failed requests"):
            verify_incident.compare([self.payment, self.payment], self.control)

    def test_payment_requires_the_same_call_on_both_sides(self):
        data = self.payment
        order, call, server, handler = data["spans"]
        received, warning = data["payment_logs"]
        other = self.failed["receipt"]["trace"]
        for record, change in (
            (data, {"dial": self.failed["dial"]}), (data, {"log": self.failed["log"]}),
            (data, {"spans": [order, call]}), (data, {"payment_logs": [warning]}),
            (data, {"payment_logs": [received, received, warning]}),
            (data, {"spans": [order, call, server, server, handler]}),
            (call, {"grpc": 14}), (call, {"grpc": 2.0}), (call, {"error": "different"}),
            (server, {"parent": order["span"]}), (server, {"trace": other}),
            (server, {"grpc": 0}), (server, {"error": "different"}),
            (handler, {"parent": call["span"]}), (handler, {"span": call["span"]}),
            (handler, {"trace": other}), (handler, {"charged": False}),
            (handler, {"synthetic": None}), (handler, {"error": "different"}),
            (received, {"trace": other}), (warning, {"span": handler["span"]}),
            (warning, {"error": "different"}), (data["metric"], {"count": 2}),
            (data["metric"]["exemplar"], {"span": server["span"]}),
        ):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                verify_incident.verify(data)

    def test_cli_with_unrelated_receipt_returns_review_without_partial_findings(self):
        self.payment["payment_logs"][0]["trace"] = self.failed["receipt"]["trace"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mixed.json"
            path.write_text(json.dumps(self.payment), encoding="utf-8")
            run = subprocess.run([sys.executable, verify_incident.__file__, verify_incident.EXAMPLE, path],
                                 cwd=folder, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("Review required", run.stderr)
        self.assertEqual(run.stdout, "")

    def test_crossed_links_and_contradictions_require_review(self):
        data = self.failed
        order, charge = data["spans"]
        other = self.control["receipt"]["trace"]
        for record, change in (
            (data["receipt"], {"grpc": 0}), (order, {"trace": other}),
            (order, {"synthetic": None}), (charge, {"parent": data["receipt"]["span"]}),
            (charge, {"grpc": 0}), (charge, {"span": order["span"]}),
            (data["dial"], {"trace": other}), (data["dial"], {"span": charge["span"]}),
            (data["dial"], {"target": "other:50051"}), (charge, {"lookup_failed": "payment"}),
            (data["log"], {"span": charge["span"]}), (data["log"], {"server.address": "elsewhere"}),
            (data["metric"], {"count": True}), (data["metric"], {"count": 2}),
            (data["metric"]["exemplar"], {"trace": other}),
            (data["metric"]["exemplar"], {"span": order["span"]}),
            (data, {"spans": [order, charge, self.control["spans"][2]]}),
            (data, {"spans": [order, charge, charge]}),
        ):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                verify_incident.report(data, self.control)
        data["dial"]["target"] = "Payment:50051"
        charge["lookup_failed"] = "payment"
        with self.assertRaises(ValueError):
            verify_incident.verify(data)

    def test_invalid_or_reused_control_requires_review(self):
        with self.assertRaises(ValueError):
            verify_incident.report(self.failed, {})
        original = self.control["receipt"]["trace"]
        repeated = self.failed["receipt"]["trace"]
        control = json.loads(json.dumps(self.control).replace(original, repeated))
        with self.assertRaisesRegex(ValueError, "separate healthy control"):
            verify_incident.report(self.failed, control)

    def test_missing_dial_exits_without_a_diagnosis(self):
        del self.failed["dial"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.json"
            path.write_text(json.dumps(self.failed), encoding="utf-8")
            run = subprocess.run([sys.executable, "-m", "scripts.verify_incident", str(path)],
                                 cwd=verify_incident.EXAMPLE.parents[2], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("Review required", run.stderr)
        self.assertEqual(run.stdout, "")
