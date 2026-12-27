"""Replay a recorded synthetic checkout without Docker or network access."""

import argparse
import json
from pathlib import Path
import re
import sys


EXAMPLE = Path(__file__).resolve().parents[1] / "cases/healthy/checkout.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(record, key):
    value = record.get(key)
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{12}", value),
            f"Missing or invalid {key} identifier.")
    return value


def verify(evidence):
    """Require the complete request path. A counter alone cannot identify an order."""
    require(isinstance(evidence, dict), "Expected a checkout recording.")
    require(evidence.keys() <= {"receipt", "spans", "log", "counter"},
            "Unexpected fields in the recording.")
    receipt = evidence.get("receipt")
    require(isinstance(receipt, dict) and receipt.keys() == {"trace", "span", "order"},
            "Missing or unexpected checkout response.")
    trace = identifier(receipt, "trace")
    parent = identifier(receipt, "span")
    order = identifier(receipt, "order")
    seen = {parent}

    spans = evidence.get("spans")
    path = [
        ("checkout", "server", "PlaceOrder"),
        ("checkout", "client", "Charge"),
        ("payment", "server", "Charge"),
        ("payment", "internal", "charge"),
    ]
    require(isinstance(spans, list) and len(spans) == len(path),
            "Expected one checkout and one complete payment attempt.")
    for row, role in zip(spans, path):
        require(isinstance(row, dict), "Missing trace record.")
        require((row.get("service"), row.get("kind"), row.get("operation")) == role,
                "Unexpected service or operation in the trace.")
        fields = {"trace", "span", "parent", "service", "kind", "operation"}
        if row["operation"] == "PlaceOrder":
            fields.update(("order", "items", "synthetic"))
        if row["kind"] == "internal":
            fields.update(("synthetic", "charged"))
        else:
            fields.add("grpc")
        require(row.keys() == fields, "Missing or unexpected span fields.")
        require(row.get("trace") == trace and row.get("parent") == parent,
                "Check the trace and parent span for each call.")
        parent = identifier(row, "span")
        require(parent not in seen, "Repeated span identifier.")
        seen.add(parent)
        if "grpc" in row:
            require(type(row.get("grpc")) is int and row["grpc"] == 0,
                    "Missing or unsuccessful gRPC result.")

    checkout, _, _, payment = spans
    require(checkout.get("order") == order and type(checkout.get("items")) is int
            and checkout["items"] == 1, "The order does not match the one-item response.")
    require(checkout.get("synthetic") == payment.get("synthetic") == "test"
            and payment.get("charged") is False, "Cannot confirm a synthetic, uncharged payment.")
    require(evidence.get("log") == {
        "service": "checkout", "event": "Order placed",
        "trace": trace, "span": checkout["span"], "order": order,
    }, "Missing or mismatched order placement log.")
    metric = evidence.get("counter")
    require(isinstance(metric, dict) and type(metric.get("value")) is int and metric == {
        "service": "payment", "name": "demo.payment.transactions", "value": 1,
    }, "Expected one completed payment in the isolated service counter.")


def report(evidence):
    verify(evidence)
    lines = [f"Synthetic checkout | trace {evidence['receipt']['trace']}"]
    for span in evidence["spans"]:
        result = "charged=false" if span["kind"] == "internal" else "gRPC OK"
        lines.append(f"  {span['service']} {span['kind']} | {span['operation']} | {result}")
    lines.append("The order log matches the response. The test payment completed without a charge.")
    lines.append("Service counter | 1 transaction in this run. The counter has no request ID.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="?", default=EXAMPLE)
    args = parser.parse_args()
    try:
        print(report(json.loads(args.recording.read_text(encoding="utf-8-sig"))))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
