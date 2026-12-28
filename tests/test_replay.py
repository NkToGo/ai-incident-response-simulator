"""Check the evidence that reaches the offline investigation page."""

import json
import re
import unittest
from unittest.mock import patch

from scripts import replay, verify_incident


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.control = json.loads(verify_incident.CONTROL.read_bytes())
        self.first = json.loads(verify_incident.EXAMPLE.read_bytes())
        self.second = json.loads(verify_incident.PAYMENT.read_bytes())

    def test_build_keeps_every_record_once_without_inventing_timing(self):
        page = replay.build()
        data = re.search(r'<script type="application/json" id="recordings">(.*?)</script>', page)
        views = json.loads(data[1])
        self.assertEqual(len(views), 3)
        for case, source in zip(views, [self.first, self.second, self.control]):
            full = case["full"]
            self.assertEqual(full["trace"], source["receipt"]["trace"])
            rows = full["records"]
            self.assertIn(full["selected"], rows)
            expected = [*source["spans"], source["receipt"], source["log"], *source.get("payment_logs", [])]
            expected.extend(source[k] for k in ("dial", "metric", "counter") if k in source)
            self.assertCountEqual([row["data"] for row in rows.values()], expected)
            self.assertEqual([r["data"] for r in rows.values() if r["kind"].endswith("span")],
                             source["spans"])
        self.assertNotIn("trace", views[2]["full"]["records"]["metric"]["data"])
        self.assertNotIn("server", views[0]["full"]["records"])
        self.assertNotIn("charged", views[1]["full"]["records"]["handler"]["data"])
        self.assertNotRegex(page, r"paymentUnreachable|paymentFailure|defaultVariant|demo\.flagd")
        self.assertNotRegex(page, r'<script[^>]+src=|<link |@import|/\* (styles|code|recordings) \*/')

    def test_same_alert_projection_for_different_traces(self):
        a, b, control = replay.recordings([self.first, self.second], self.control)
        self.assertEqual(a["alert"], b["alert"])
        self.assertEqual(a["alert"]["finding"], "Review required")
        self.assertEqual(list(a["alert"]["records"]), ["log"])
        self.assertEqual(a["alert"]["records"]["log"]["data"],
                         {"event": "failed to charge card", "server.address": "payment:50051"})
        self.assertNotIn("alert", control)
        for hidden in ("Invalid token", "badAddress", a["full"]["trace"], b["full"]["trace"]):
            self.assertNotIn(hidden, json.dumps(a["alert"]))

    def test_findings_follow_evidence_when_order_and_destination_change(self):
        self.first["dial"]["target"] = "elsewhere:8443"
        self.first["spans"][1]["lookup_failed"] = "elsewhere"
        b, a, control = replay.recordings([self.second, self.first], self.control)
        self.assertEqual(b["full"]["finding"], "Check payment handling")
        self.assertIn("elsewhere:8443", a["full"]["summary"])
        self.assertNotIn("badAddress", json.dumps(a))
        self.assertEqual(control["full"]["finding"], "Healthy checkout")

    def test_invalid_or_mixed_evidence_cannot_be_published(self):
        for row, changes in (
            (self.first, {"dial": None}),
            (self.second, {"payment_logs": []}),
            (self.second["payment_logs"][0], {"trace": self.first["receipt"]["trace"]}),
            (self.second["spans"][3], {"charged": True}),
            (self.control["spans"][3], {"synthetic": None}),
        ):
            with self.subTest(changes=changes), patch.dict(row, changes), self.assertRaises(ValueError):
                replay.recordings([self.first, self.second], self.control)
        with self.assertRaises(ValueError):
            replay.recordings([self.first, self.first], self.control)
