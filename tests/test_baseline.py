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


class FailedExportTests(unittest.TestCase):
    def setUp(self):
        self.receipt = {"trace": "abc", "parent": "root", "grpc": 13}
        self.dial = 'INFO: [core] original dial target is: "other:50051" trace_id=abc span_id=def'
        dns = "dns: A record lookup error: lookup other on 127.0.0.11:53: server misbehaving"
        self.status = field("rpc.grpc.status_code", "14", "intValue")
        rpc = [field("rpc.system", "grpc"), field("rpc.service", "oteldemo.PaymentService"),
               field("rpc.method", "Charge"), self.status]
        self.charge = {"traceId": "abc", "spanId": "aaa", "parentSpanId": "def", "kind": 3,
                       "name": "oteldemo.PaymentService/Charge", "attributes": rpc,
                       "status": {"code": 2, "message": dns}}
        self.order = {
            "traceId": "abc", "spanId": "def", "parentSpanId": "root", "kind": 2,
            "name": "oteldemo.CheckoutService/PlaceOrder", "status": {"code": 2},
            "events": [{"name": "feature_flag.evaluation"}],
            "attributes": [field("rpc.system", "grpc"), field("rpc.method", "PlaceOrder"),
                           field("rpc.service", "oteldemo.CheckoutService"),
                           field("user_agent.synthetic.type", "test"),
                           field("rpc.grpc.status_code", "13", "intValue")],
        }
        self.log = {"traceId": "abc", "spanId": "def", "severityText": "ERROR",
                    "body": {"stringValue": "failed to charge card: " + dns},
                    "attributes": [field("server.address", "payment:50051"), self.status]}
        self.order["status"]["message"] = self.log["body"]["stringValue"]
        self.point = {"attributes": rpc, "count": "1", "exemplars": [{"traceId": "abc", "spanId": "aaa"}]}
        metric = {"name": "rpc.client.duration", "histogram": {
            "aggregationTemporality": 2, "dataPoints": [self.point],
        }}
        self.exports = [
            group("checkout", "Spans", "spans", [self.order, self.charge]),
            group("checkout", "Logs", "logRecords", [self.log]),
            group("checkout", "Metrics", "metrics", [metric]),
        ]

    def test_select_contextual_dial_and_deduplicate_cumulative_samples(self):
        diagnostics = '\n'.join(['INFO: [core] original dial target is: "payment:50051"',
                                  self.dial.replace("abc", "fff"), self.dial])
        self.exports.append(deepcopy(self.exports[-1]))
        data = observe.reduce_order(self.receipt, self.exports, diagnostics)
        self.assertEqual(data["spans"][1]["lookup_failed"], "other")
        self.assertEqual(data["dial"]["target"], "other:50051")
        self.assertEqual(data["metric"]["count"], 1)
        for excluded in ("127.0.0.11", "server misbehaving", "feature_flag", "trace_id"):
            self.assertNotIn(excluded, json.dumps(data))

    def test_missing_duplicate_or_mismatched_target(self):
        for line in ("", self.dial.split(" trace_id")[0], self.dial + "\n" + self.dial,
                     self.dial.replace("abc", "fff"), self.dial.replace("def", "aaa"),
                     self.dial.replace("other", "different")):
            with self.subTest(line=line), self.assertRaises(ValueError):
                observe.reduce_order(self.receipt, self.exports, line)

    def test_conflicts_in_trace_log_and_metrics(self):
        for record, change in (
            (self.charge["status"], {"message": "Unavailable"}),
            (self.order, {"events": [{"name": "charged"}]}),
            (self.log["body"], {"stringValue": self.log["body"]["stringValue"].replace("other", "payment")}),
            (self.point, {"exemplars": []}), (self.point, {"count": "2"}),
            (self.point["exemplars"][0], {"spanId": "def"}),
        ):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                observe.reduce_order(self.receipt, self.exports, self.dial)
        payment = {"traceId": "unrelated"}
        self.exports.append(group("payment", "Spans", "spans", [payment]))
        observe.reduce_order(self.receipt, self.exports, self.dial)
        payment["traceId"] = "abc"
        with self.assertRaisesRegex(ValueError, "conflicts"):
            observe.reduce_order(self.receipt, self.exports, self.dial)

    def received_request(self):
        error = "Payment request failed. Invalid token. context.label=private"
        rpc_error = "rpc error: code = Unknown desc = " + error
        detail = "could not charge the card: " + rpc_error
        self.status["value"]["intValue"] = "2"
        self.charge["status"]["message"] = error
        self.charge["events"] = [{"name": "exception", "attributes": [field("exception.message", rpc_error)]}]
        self.log["body"]["stringValue"] = "failed to charge card: " + detail
        self.order["status"]["message"] = self.log["body"]["stringValue"]
        self.log["attributes"].append(field("exception.message", detail))
        server = {
            "traceId": "abc", "spanId": "bbb", "parentSpanId": "aaa", "kind": 2,
            "name": "grpc.oteldemo.PaymentService/Charge", "status": {"code": 2, "message": error},
            "attributes": self.charge["attributes"][:-1] + [field("grpc.error_message", error)],
        }
        handler = {
            "traceId": "abc", "spanId": "ccc", "parentSpanId": "bbb", "kind": 1,
            "name": "charge", "status": {"code": 2, "message": error},
            "attributes": [field("user_agent.synthetic.type", "test")],
            "events": [{"name": "exception", "attributes": [field("exception.message", error)]}],
        }
        self.exports.append(group("payment", "Spans", "spans", [server, handler]))
        for scope, structured in (
            ("payment-logger", field("err", {"values": [field("message", error)]}, "kvlistValue")),
            ("@opentelemetry/instrumentation-pino", field("exception.message", error)),
        ):
            receipt = {"traceId": "abc", "spanId": "bbb", "severityText": "info",
                       "timeUnixNano": "10", "body": {"stringValue": "Charge request received."}}
            warning = {"traceId": "abc", "spanId": "bbb", "severityText": "warn",
                       "timeUnixNano": "11", "body": {"stringValue": error},
                       "attributes": [structured, field("exception.stacktrace", "private stack")]}
            batch = group("payment", "Logs", "logRecords", [receipt, warning])
            stream = batch["resourceLogs"][0]["scopeLogs"][0]
            stream["scope"] = {"name": scope}
            self.exports.append(batch)
        return server, handler, stream

    def test_log_copies_describe_one_payment_without_raw_data(self):
        _, _, stream = self.received_request()
        stream["logRecords"].append({"traceId": "unrelated"})
        data = observe.reduce_order(self.receipt, self.exports)
        self.assertEqual(len(data["payment_logs"]), 2)
        self.assertEqual(data["payment_logs"][1]["error"], "Invalid token")
        self.assertEqual(data["payment_logs"][0]["span"], data["spans"][2]["span"])
        self.assertNotIn("grpc", data["spans"][2])
        self.assertNotIn("charged", data["spans"][3])
        for excluded in ("private", "context.label", "feature_flag", "stacktrace", "traceId"):
            self.assertNotIn(excluded, json.dumps(data))

    def test_ambiguous_or_incomplete_payment_exports_require_review(self):
        server, handler, stream = self.received_request()
        receipt, warning = stream["logRecords"]
        for row, change in (
            (stream, {"logRecords": [receipt, warning, warning]}),
            (stream, {"logRecords": [warning]}), (receipt, {"spanId": "ccc"}),
            (warning, {"timeUnixNano": "12"}), (warning, {"traceId": "other"}),
            (warning, {"body": {"stringValue": "Transaction complete."}}),
            (self.charge, {"events": []}), (self.order["status"], {"message": "different"}),
            (self.log["body"], {"stringValue": "failed to charge card: no"}),
            (server, {"parentSpanId": "def"}), (server["status"], {"code": 1}),
            (handler, {"events": []}), (handler["status"], {"message": "unexpected error"}),
            (handler, {"attributes": handler["attributes"] + [field("demo.payment.charged", True, "boolValue")]}),
        ):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaises(ValueError):
                observe.reduce_order(self.receipt, self.exports)
        with self.assertRaisesRegex(ValueError, "new dial"):
            observe.reduce_order(self.receipt, self.exports, self.dial)
        self.exports.append(group("payment", "Metrics", "metrics", [{"name": "demo.payment.transactions"}]))
        with self.assertRaisesRegex(ValueError, "completed transaction"):
            observe.reduce_order(self.receipt, self.exports)
