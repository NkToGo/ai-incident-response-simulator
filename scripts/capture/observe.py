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


def scoped_records(exports, signal, field, service, trace):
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
                        yield scope.get("scope", {}).get("name"), row


def records(exports, signal, field, service, trace=None):
    for _, row in scoped_records(exports, signal, field, service, trace):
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


def failed_call_metric(exports, alias, expected_status):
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
            require(status == expected_status, "Conflicting Charge outcomes.")
            for sample in point.get("exemplars", []):
                samples.append({"service": "checkout", "name": metric["name"], "operation": "Charge",
                                "grpc": status, "count": int(point["count"]),
                                "exemplar": {"trace": alias(sample["traceId"]),
                                             "span": alias(sample["spanId"])}})
    require(samples and all(s == samples[0] for s in samples), "Missing or conflicting Charge samples.")
    return samples[0]


def dial_targets(diagnostics, trace):
    # The configured channel created at startup has no request context.
    pattern = r'INFO: \[core\] original dial target is: "([^"]+)" trace_id=(\w+) span_id=(\w+)$'
    return [m for line in diagnostics.splitlines()
            if (m := re.search(pattern, line)) and m[2] == trace]


def payment_error(message):
    # Keep only the reported error. Drop contextual attributes and stack traces.
    match = re.fullmatch(r"Payment request failed\. (Invalid token)\.(?: [\w.]+=\w+)*", message)
    require(match, "Missing or unexpected payment error.")
    return match[1]


def charge_failure(row, kind, grpc):
    message = row["status"].get("message", "")
    if kind == "client" and grpc == 14:
        dns = DNS_FAILURE.match(message)
        require(dns, "Missing failed DNS lookup on Charge.")
        return {"lookup_failed": dns[1]}

    error = payment_error(message)
    if kind == "server":
        # The Node server exports the error without a numeric gRPC status.
        require(not any(a["key"] == "rpc.grpc.status_code" for a in row["attributes"])
                and attr(row, "grpc.error_message") == message,
                "Conflicting payment server result.")
    else:
        event = one((e for e in row.get("events", []) if e["name"] == "exception"),
                    "Charge exception")
        prefix = "rpc error: code = Unknown desc = " if kind == "client" else ""
        require(attr(event, "exception.message") == prefix + message, "Conflicting Charge exception.")
    return {"error": error}


def payment_logs(exports, trace, alias):
    """The Pino instrumentation and the payment logger export the same two events."""
    pino = "@opentelemetry/instrumentation-pino"
    streams = {pino: {}, "payment-logger": {}}
    for scope, row in scoped_records(exports, "Logs", "logRecords", "payment", trace):
        level = row.get("severityText")
        require(scope in streams and level in ("info", "warn") and level not in streams[scope],
                "Unexpected or repeated payment log.")
        body = row["body"]["stringValue"]
        if level == "warn":
            if scope == pino:
                message = attr(row, "exception.message")
            else:
                error = attr(row, "err", "kvlistValue")
                require(error, "Missing structured payment error.")
                message = attr({"attributes": error["values"]}, "message")
            require(body == message, "Conflicting payment warning.")
        timestamp = row.get("timeUnixNano")
        require(isinstance(timestamp, str) and timestamp.isdecimal(), "Missing payment log time.")
        streams[scope][level] = (int(timestamp), row["spanId"], body)
    pair = streams[pino]
    require(pair.keys() == {"info", "warn"} and pair == streams["payment-logger"],
            "Missing or inconsistent copies of the payment logs.")
    received, server, event = pair["info"]
    failed, span_id, message = pair["warn"]
    require(event == "Charge request received." and server == span_id and 0 < received <= failed,
            "Check the payment receipt and warning.")
    context = {"service": "payment", "trace": alias(trace), "span": alias(server)}
    return [{**context, "event": "Charge request received"},
            {**context, "event": "Payment request failed", "error": payment_error(message)}]


def checkout_failure(logs):
    def message(row):
        return row["body"].get("stringValue", "")

    require(not any(message(r).startswith(("Order placed: ", "Payment charged: ")) for r in logs),
            "Checkout also reported a completed transaction.")
    log = one((r for r in logs if message(r).startswith("failed to charge card: ")),
              "checkout failure log")
    require(log.get("severityText") == "ERROR", "Expected an error log.")
    return log


def failure_log(log, charge, alias):
    message = log["body"]["stringValue"]
    if "lookup_failed" in charge:
        require("Payment request failed." not in message, "Conflicting payment error.")
        for lookup in DNS_FAILURE.findall(message):
            require(lookup.lower() == charge["lookup_failed"].lower(),
                    "The error log describes another lookup.")
    else:
        detail = attr(log, "exception.message")
        prefix = "could not charge the card: rpc error: code = Unknown desc = "
        require(isinstance(detail, str) and detail.startswith(prefix)
                and message == "failed to charge card: " + detail
                and payment_error(detail[len(prefix):]) == charge["error"],
                "The checkout log and payment error disagree.")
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
    logs = list(records(exports, "Logs", "logRecords", "checkout", trace))
    failure = checkout_failure(logs) if failed else None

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
            if not (failed and service == "payment"):
                result["grpc"] = integer(row, "rpc.grpc.status_code")
        if result["operation"] == "PlaceOrder":
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
            if failed:
                require(row["status"].get("message") == failure["body"]["stringValue"],
                        "The PlaceOrder failure and checkout log disagree.")
            else:
                result["order"] = alias(attr(row, "demo.order.id"))
                result["items"] = integer(row, "demo.order.items.count")
        elif failed:
            result.update(charge_failure(row, kind, result.get("grpc")))
        if kind == "internal":
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
            if failed:
                require(not any(a["key"] == "demo.payment.charged" for a in row["attributes"]),
                        "The handler also recorded a payment outcome.")
            else:
                result["charged"] = attr(row, "demo.payment.charged", "boolValue")
        return result

    spans = [
        span("checkout", "oteldemo.CheckoutService/PlaceOrder", "server"),
        span("checkout", "oteldemo.PaymentService/Charge", "client"),
    ]
    charge = spans[1]
    if "lookup_failed" not in charge:
        spans.extend([span("payment", "grpc.oteldemo.PaymentService/Charge", "server"),
                      span("payment", "charge", "internal")])
    if failed:
        require("orderId" not in receipt and not any(
            m["name"] == "demo.payment.transactions"
            for m in records(exports, "Metrics", "metrics", "payment")
        ), "A completed transaction conflicts with this failed checkout.")
        response["grpc"] = receipt["grpc"]
        evidence = {"receipt": response, "spans": spans, "log": failure_log(failure, charge, alias),
                    "metric": failed_call_metric(exports, alias, charge["grpc"])}
        targets = dial_targets(diagnostics, trace)
        if "lookup_failed" in charge:
            require(not any(records(exports, "Spans", "spans", "payment", trace))
                    and not any(records(exports, "Logs", "logRecords", "payment", trace)),
                    "Payment evidence conflicts with a failed lookup.")
            dial = one(targets, "request-linked gRPC dial target")
            evidence["dial"] = {"trace": alias(dial[2]), "span": alias(dial[3]), "target": dial[1]}
        else:
            require(not targets, "Unexpected new dial during the payment request.")
            evidence["payment_logs"] = payment_logs(exports, trace, alias)
        verify_incident.verify(evidence)
        return evidence

    response["order"] = alias(receipt["orderId"])
    log = one((r for r in logs if r["body"].get("stringValue", "").startswith("Order placed: ")),
              "order placement log")
    placement = {"service": "checkout", "event": "Order placed", "trace": alias(log["traceId"]),
                 "span": alias(log["spanId"]), "order": alias(attr(log, "demo.order.id"))}
    evidence = {"receipt": response, "spans": spans, "log": placement,
                "counter": transactions(exports)}
    verify(evidence)
    return evidence
