"""Reduce OTLP file exports to the evidence used by the offline replay."""

import secrets

from scripts.verify_baseline import require, verify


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


def reduce_order(receipt, exports):
    """Alias identifiers consistently within this capture. Copy no free text or payloads."""
    aliases = {}

    def alias(value):
        require(isinstance(value, str) and value.strip(), "Missing correlation identifier.")
        if value not in aliases:
            aliases[value] = secrets.token_hex(6)
        return aliases[value]

    trace = receipt["trace"]
    response = {"trace": alias(trace), "span": alias(receipt["parent"]),
                "order": alias(receipt["orderId"])}

    def span(service, name, kind):
        rows = records(exports, "Spans", "spans", service, trace)
        row = one((r for r in rows if r["name"] == name), f"{service} {name} span")
        require(row["kind"] == {"internal": 1, "server": 2, "client": 3}[kind]
                and row["status"].get("code", 0) in (0, 1)
                and not any(e["name"] == "exception" for e in row.get("events", [])),
                "Unexpected span kind or failed operation.")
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
            result["order"] = alias(attr(row, "demo.order.id"))
            result["items"] = integer(row, "demo.order.items.count")
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
        if kind == "internal":
            result["synthetic"] = attr(row, "user_agent.synthetic.type")
            result["charged"] = attr(row, "demo.payment.charged", "boolValue")
        return result

    spans = [
        span("checkout", "oteldemo.CheckoutService/PlaceOrder", "server"),
        span("checkout", "oteldemo.PaymentService/Charge", "client"),
        span("payment", "grpc.oteldemo.PaymentService/Charge", "server"),
        span("payment", "charge", "internal"),
    ]
    logs = records(exports, "Logs", "logRecords", "checkout", trace)
    log = one((r for r in logs if r["body"].get("stringValue", "").startswith("Order placed: ")),
              "order placement log")
    placement = {"service": "checkout", "event": "Order placed", "trace": alias(log["traceId"]),
                 "span": alias(log["spanId"]), "order": alias(attr(log, "demo.order.id"))}
    evidence = {"receipt": response, "spans": spans, "log": placement,
                "counter": transactions(exports)}
    verify(evidence)
    return evidence
