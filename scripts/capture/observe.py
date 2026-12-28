"""Reduce OTLP file exports to the evidence used by the offline replay."""

import re
import secrets

from scripts import verify_incident
from scripts.verify_baseline import require, verify


DNS_FAILURE = re.compile(r"dns: (?:A|AAAA) record lookup error: lookup ([\w-]+)(?= on |:)")


def attr(record, key, kind="stringValue"):
    matches = [a["value"].get(kind) for a in record.get("attributes", []) if a["key"] == key]
    require(len(matches) <= 1, f"Ambiguous {key} attribute.")
    return matches[0] if matches else None


def integer(record, key):
    value = attr(record, key, "intValue")
    require(isinstance(value, str) and value.isdecimal(), f"Missing or invalid {key}.")
    return int(value)


def records(exports, signal, field, service, trace=None):
    for batch in exports:
        for group in batch.get("resource" + signal, []):
            resource = group["resource"]
            if attr(resource, "service.name") != service:
                continue
            for scope in group["scope" + signal]:
                for row in scope.get(field, []):
                    if trace is None or row.get("traceId") == trace:
                        require(attr(resource, "service.version") == "3.2.0",
                                "Unexpected demo service version.")
                        yield row


def one(rows, label):
    matches = list(rows)
    require(len(matches) == 1, f"Expected exactly one {label}.")
    return matches[0]


def transactions(exports):
    # Repeated exports of the same cumulative count are not additional transactions.
    counts = []
    for metric in records(exports, "Metrics", "metrics", "payment"):
        if metric["name"] != "demo.payment.transactions":
            continue
        total = metric["sum"]
        require(total["isMonotonic"] is True and total["aggregationTemporality"] == 2,
                "Expected a cumulative payment counter.")
        point = one(total["dataPoints"], "payment counter series")
        require(attr(point, "demo.payment.currency") == "USD", "Unexpected payment currency.")
        counts.append(point["asDouble"])
    require(counts and all(type(n) is int and n == 1 for n in counts),
            "Missing or conflicting payment counter.")
    return {"service": "payment", "name": "demo.payment.transactions", "value": counts[-1]}


def failed_call_metric(exports, alias):
    """Keep the one failed RPC sample, including the exemplar linking it to a span."""
    samples = []
    for metric in records(exports, "Metrics", "metrics", "checkout"):
        if metric["name"] != "rpc.client.duration":
            continue
        histogram = metric["histogram"]
        require(histogram["aggregationTemporality"] == 2, "Expected cumulative RPC counts.")
        for point in histogram["dataPoints"]:
            if (attr(point, "rpc.service") != "oteldemo.PaymentService"
                    or attr(point, "rpc.method") != "Charge"):
                continue
            require(point["count"] == "1" and attr(point, "rpc.system") == "grpc",
                    "Expected one Charge call in the isolated shop.")
            status = integer(point, "rpc.grpc.status_code")
            require(status == 14, "Conflicting Charge outcomes.")
            for sample in point.get("exemplars", []):
                samples.append({"service": "checkout", "name": metric["name"], "operation": "Charge",
                                "grpc": status, "count": int(point["count"]),
                                "exemplar": {"trace": alias(sample["traceId"]),
                                             "span": alias(sample["spanId"])}})
    require(samples and all(s == samples[0] for s in samples), "Missing or conflicting Charge samples.")
    return samples[0]


def dial_target(diagnostics, trace, alias):
    # The configured channel created at startup has no request context.
    pattern = r'INFO: \[core\] original dial target is: "([^"]+)" trace_id=(\w+) span_id=(\w+)$'
    matches = (m for line in diagnostics.splitlines()
               if (m := re.search(pattern, line)) and m[2] == trace)
    match = one(matches, "request-linked gRPC dial target")
    return {"trace": alias(match[2]), "span": alias(match[3]), "target": match[1]}


def failure_log(logs, host, alias):
    def message(row):
        return row["body"].get("stringValue", "")

    require(not any(message(r).startswith(("Order placed: ", "Payment charged: ")) for r in logs),
            "Checkout also reported a completed transaction.")
    log = one((r for r in logs if message(r).startswith("failed to charge card: ")),
              "checkout failure log")
    require(log.get("severityText") == "ERROR", "Expected an error log.")
    for lookup in DNS_FAILURE.findall(message(log)):
        require(lookup.lower() == host.lower(), "The error log describes another lookup.")
    return {"service": "checkout", "event": "failed to charge card",
            "trace": alias(log["traceId"]), "span": alias(log["spanId"]),
            "server.address": attr(log, "server.address"),
            "grpc": integer(log, "rpc.grpc.status_code")}


def reduce_order(receipt, exports, diagnostics=""):
    """Alias identifiers consistently within this capture. Copy no free text or payloads."""
    aliases = {}

    def alias(value):
        require(isinstance(value, str) and value.strip(), "Missing correlation identifier.")
        if value not in aliases:
            aliases[value] = secrets.token_hex(6)
        return aliases[value]

    trace = receipt["trace"]
    response = {"trace": alias(trace), "span": alias(receipt["parent"])}
    failed = "grpc" in receipt

    def span(service, name, kind):
        rows = records(exports, "Spans", "spans", service, trace)
        row = one((r for r in rows if r["name"] == name), f"{service} {name} span")
        require(row["kind"] == {"internal": 1, "server": 2, "client": 3}[kind],
                "Unexpected span kind.")
        if failed:
            require(row["status"].get("code") == 2, "Expected a failed span.")
            require(not any(e["name"] in ("charged", "shipped") for e in row.get("events", [])),
                    "Checkout progressed beyond the failed call.")
        else:
            require(row["status"].get("code", 0) in (0, 1)
                    and not any(e["name"] == "exception" for e in row.get("events", [])),
                    "Unexpected failed operation.")
        result = {
            "trace": alias(row["traceId"]), "span": alias(row["spanId"]),
            "parent": alias(row["parentSpanId"]), "service": service,
            "kind": kind, "operation": name.split("/")[-1],
        }
        if kind != "internal":
            require(attr(row, "rpc.system") == "grpc"
                    and attr(row, "rpc.method") == result["operation"]
                    and attr(row, "rpc.service") == name.split("/")[0].removeprefix("grpc."),
                    "Conflicting RPC attributes.")
            result["grpc"] = integer(row, "rpc.grpc.status_code")
        if result["operation"] == "PlaceOrder":
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
            if not failed:
                result["order"] = alias(attr(row, "demo.order.id"))
                result["items"] = integer(row, "demo.order.items.count")
        if failed and kind == "client":
            dns = DNS_FAILURE.match(row["status"].get("message", ""))
            require(dns, "Missing failed DNS lookup on Charge.")
            result["lookup_failed"] = dns[1]
        if kind == "internal":
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
            result["charged"] = attr(row, "demo.payment.charged", "boolValue")
        return result

    spans = [
        span("checkout", "oteldemo.CheckoutService/PlaceOrder", "server"),
        span("checkout", "oteldemo.PaymentService/Charge", "client"),
    ]
    logs = list(records(exports, "Logs", "logRecords", "checkout", trace))
    if failed:
        require("orderId" not in receipt
                and not any(records(exports, "Spans", "spans", "payment", trace))
                and not any(records(exports, "Logs", "logRecords", "payment", trace)),
                "Payment or order completion evidence conflicts with a failed lookup.")
        response["grpc"] = receipt["grpc"]
        evidence = {"receipt": response, "spans": spans,
                    "log": failure_log(logs, spans[1]["lookup_failed"], alias),
                    "dial": dial_target(diagnostics, trace, alias),
                    "metric": failed_call_metric(exports, alias)}
        verify_incident.verify(evidence)
        return evidence

    response["order"] = alias(receipt["orderId"])
    spans.extend([span("payment", "grpc.oteldemo.PaymentService/Charge", "server"),
                  span("payment", "charge", "internal")])
    log = one((r for r in logs if r["body"].get("stringValue", "").startswith("Order placed: ")),
              "order placement log")
    placement = {"service": "checkout", "event": "Order placed", "trace": alias(log["traceId"]),
                 "span": alias(log["spanId"]), "order": alias(attr(log, "demo.order.id"))}
    evidence = {"receipt": response, "spans": spans, "log": placement,
                "counter": transactions(exports)}
    verify(evidence)
    return evidence
