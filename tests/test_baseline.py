"""Replay, correlation and capture checks that run without Docker."""

from copy import deepcopy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import verify_baseline as baseline
from scripts.capture import __main__ as capture_cli
from scripts.capture import observe


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.example = json.loads(baseline.EXAMPLE.read_text(encoding="utf-8"))

    def test_recorded_path(self):
        report = baseline.report(self.example)
        self.assertIn("checkout client | Charge", report)
        self.assertIn("payment server | Charge", report)
        self.assertIn("charged=false", report)
        self.assertIn("no request ID", report)

    def test_missing_and_duplicate_records(self):
        for key in self.example:
            with self.subTest(key=key), self.assertRaises(ValueError):
                baseline.verify({k: v for k, v in self.example.items() if k != key})
        spans = self.example["spans"]
        for i in range(len(spans)):
            for changed in (spans[:i] + spans[i + 1:], spans + [spans[i]]):
                with self.subTest(i=i), self.assertRaises(ValueError):
                    baseline.verify({**self.example, "spans": changed})

    def test_every_identifier_must_match(self):
        records = [self.example["receipt"], *self.example["spans"], self.example["log"]]
        for record in records:
            for key in record.keys() & {"trace", "span", "parent", "order"}:
                # The final leaf has no child referencing it. It must still be unique.
                leaf = record is self.example["spans"][-1] and key == "span"
                other = self.example["receipt"]["span"] if leaf else "0" * 12
                for bad in (None, "", other):
                    with self.subTest(key=key, bad=bad), patch.dict(record, {key: bad}):
                        with self.assertRaises(ValueError):
                            baseline.verify(self.example)

    def test_contradictions_do_not_pass_as_success(self):
        spans = self.example["spans"]
        for record, change in (
            (spans[1], {"grpc": False}), (spans[2], {"grpc": 14}),
            (spans[2], {"service": "checkout"}), (spans[2], {"error": "failed"}),
            (spans[0], {"items": True}), (spans[0], {"synthetic": None}),
            (spans[3], {"charged": 0}), (spans[3], {"charged": True}),
            (self.example["counter"], {"value": 2}), (self.example["counter"], {"value": True}),
        ):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                baseline.verify(self.example)

    def test_cli_with_incomplete_file_requests_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "incomplete.json"
            path.write_text('{"spans":[]}', encoding="utf-8")
            result = subprocess.run([sys.executable, baseline.__file__, str(path)], cwd=folder,
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Review required", result.stderr)
        self.assertEqual(result.stdout, "")


def field(key, value, kind="stringValue"):
    return {"key": key, "value": {kind: value}}


def group(service, kind, key, rows):
    resource = [field("service.name", service), field("service.version", "3.2.0")]
    return {"resource" + kind: [{"resource": {"attributes": resource},
                                "scope" + kind: [{key: rows}]}]}


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.receipt = {"trace": "private-trace", "parent": "root", "orderId": "private-order"}

        def span(name, kind, parent, child):
            attrs = []
            if kind != 1:
                service, method = name.removeprefix("grpc.").split("/")
                attrs.extend([field("rpc.system", "grpc"), field("rpc.method", method),
                              field("rpc.service", service), field("rpc.grpc.status_code", "0", "intValue")])
            return {"traceId": "private-trace", "spanId": child, "parentSpanId": parent,
                    "name": name, "kind": kind, "status": {}, "attributes": attrs}

        order = span("oteldemo.CheckoutService/PlaceOrder", 2, "root", "checkout")
        order["attributes"].extend([field("demo.order.id", "private-order"),
                                    field("demo.order.items.count", "1", "intValue"),
                                    field("user_agent.synthetic.type", "test"),
                                    field("user.id", "private-user")])
        client = span("oteldemo.PaymentService/Charge", 3, "checkout", "client")
        server = span("grpc.oteldemo.PaymentService/Charge", 2, "client", "server")
        action = span("charge", 1, "server", "internal")
        action["attributes"].extend([field("user_agent.synthetic.type", "test"),
                                     field("demo.payment.charged", False, "boolValue")])
        self.payment = [server, action]
        self.log = {"traceId": "private-trace", "spanId": "checkout",
                    "body": {"stringValue": "Order placed: private-order"},
                    "attributes": [field("demo.order.id", "private-order")]}
        point = {"asDouble": 1, "attributes": [field("demo.payment.currency", "USD")]}
        self.metric = {"name": "demo.payment.transactions", "sum": {
            "isMonotonic": True, "aggregationTemporality": 2, "dataPoints": [point],
        }}
        self.exports = [
            group("checkout", "Spans", "spans", [client, order]),
            group("payment", "Spans", "spans", self.payment),
            group("checkout", "Logs", "logRecords", [self.log]),
            group("payment", "Metrics", "metrics", [self.metric]),
        ]

    def test_ignore_unrelated_records_and_scrub_before_output(self):
        self.payment.append({**self.payment[0], "traceId": "unrelated"})
        self.exports.append(deepcopy(self.exports[-1]))
        evidence = observe.reduce_order(self.receipt, self.exports)
        self.assertNotIn("private-", json.dumps(evidence))
        self.assertEqual(evidence["counter"]["value"], 1)
        baseline.verify(evidence)

    def test_wait_for_late_telemetry_without_placing_another_order(self):
        run = Mock(side_effect=[json.dumps(self.receipt), b"first", b"second"])
        with (patch.object(capture_cli.time, "sleep"),
              patch.object(capture_cli, "batches", side_effect=[[], self.exports])):
            baseline.verify(capture_cli.capture(run))
        self.assertEqual([call.args[0] for call in run.call_args_list], ["run", "cp", "cp"])

    def test_never_join_other_requests_or_ambiguous_spans(self):
        for record, change in (
            (self.receipt, {"orderId": "other"}), (self.log, {"traceId": "other"}),
            (self.payment[0], {"parentSpanId": "other"}), (self.payment[1], {"traceId": "other"}),
            (self.payment[0], {"status": {"code": 2}}), (self.payment[1], {"spanId": ""}),
            (self.metric["sum"], {"aggregationTemporality": 1}),
        ):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                observe.reduce_order(self.receipt, self.exports)
        self.payment.append(deepcopy(self.payment[0]))
        with self.assertRaises(ValueError):
            observe.reduce_order(self.receipt, self.exports)
