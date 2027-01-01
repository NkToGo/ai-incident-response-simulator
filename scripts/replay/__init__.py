"""Package verified demo orders and a separate, local recovery simulation."""

import json
from pathlib import Path

from scripts import verify_incident


HERE = Path(__file__).parent


def record(kind, title, note, data):
    return {"kind": kind, "title": title, "note": note, "data": data}


def alert_view(log):
    """Project just the two fields shared by both alerts."""
    return {
        "finding": "Review required",
        "summary": "The logged address comes from configuration. Open the full evidence to see where the call went.",
        "selected": "log",
        "records": {"log": record(
            "Log", "Checkout reported a failed charge",
            "This alert cannot tell you whether payment received the call. Check the client span and look for a matching payment span.",
            {key: log[key] for key in ("event", "server.address")},
        )},
    }


def full_view(order):
    """Follow the call chain, then the response. Metrics have no timeline position."""
    checkout, call, *payment = order["spans"]
    failed = "grpc" in order["receipt"]
    log = order["log"]
    rows = {}
    rows["order"] = record(
        "Server span", "Checkout received PlaceOrder",
        "The test client supplied the parent ID. This span covers checkout's work, including the outgoing Charge call.",
        checkout,
    )
    if "lookup_failed" in call:
        target = order["dial"]["target"]
        rows["dial"] = record(
            "Connection", "Client selected a destination",
            f"Checkout selected {target} for this order. The dial record and checkout log refer to the same PlaceOrder span.",
            order["dial"],
        )
        rows["call"] = record(
            "Client span", "DNS lookup failed",
            f"Checkout tried to resolve {call['lookup_failed']} during Charge. The hostname matches the dial target. No payment span was recorded.",
            call,
        )
        selected, finding = "call", "Check routing"
        summary = f"Checkout logged {log['server.address']} but tried {target}. Check why it selected that address."
    else:
        server, handler = payment
        rows["call"] = record(
            "Client span", "Checkout called Charge",
            "The payment server names this outgoing span as its parent. That link establishes which call reached payment.",
            call,
        )
        rows["server"] = record(
            "Server span", "Payment received Charge",
            "The payment service recorded this operation under the same trace as the checkout request.",
            server,
        )
        if failed:
            received, warning = order["payment_logs"]
            rows["received"] = record(
                "Log", "Payment logged receipt",
                "The receipt and warning both identify the same payment server span.", received,
            )
            rows["handler"] = record(
                "Internal span", "Payment handler reported an error",
                f"The handler reported “{handler['error']}” before the synthetic charge check. The recording has no charged field for this attempt.",
                handler,
            )
            rows["warning"] = record(
                "Log", "Payment logged a warning",
                "The warning agrees with the handler and the error returned to checkout.", warning,
            )
            selected, finding = "handler", "Check payment handling"
            summary = f"Payment received the call and reported “{handler['error']}”. Investigate why the handler returned that error."
        else:
            rows["handler"] = record(
                "Internal span", "Payment skipped the test charge",
                "The handler marked this as a test request and explicitly recorded charged=false.", handler,
            )
            selected, finding = "handler", "Healthy checkout"
            summary = "Payment received the request and skipped the charge. Checkout returned an order for one item."

    rows["log"] = record(
        "Log", "Checkout logged a failed charge" if failed else "Checkout logged the order",
        "The address identifies the configured service. This field alone cannot show where the request went."
        if failed else "The order ID matches the response and the PlaceOrder span.",
        log,
    )
    rows["receipt"] = record(
        "Response", "Client received an error" if failed else "Client received the order",
        "Both failures returned Internal (13). Follow the Charge call to distinguish them."
        if failed else "The test client confirmed that the order contained the requested item.",
        order["receipt"],
    )
    rows["metric"] = record(
        "Metric", "One failed Charge call" if failed else "One payment transaction",
        "The exemplar links this cumulative count to the outgoing Charge span. Repeated exports still describe one call."
        if failed else "This counter covers the entire shop run. It has no trace ID and cannot establish receipt for a specific order.",
        order["metric"] if failed else order["counter"],
    )
    return {"trace": checkout["trace"], "selected": selected, "finding": finding,
            "summary": summary, "records": rows}


def recordings(failures, control):
    # Apply the same strict field, status and cross-request checks as the CLI.
    verify_incident.compare(failures, control)
    return [{"full": full_view(order), "alert": alert_view(order["log"])} for order in failures] + [
        {"full": full_view(control)}
    ]


def build():
    def read(path):
        return json.loads(path.read_bytes())

    cases = recordings([read(verify_incident.EXAMPLE), read(verify_incident.PAYMENT)],
                       read(verify_incident.CONTROL))
    page = (HERE / "index.html").read_text(encoding="utf-8")
    page = page.replace("/* styles */", (HERE / "replay.css").read_text(encoding="utf-8"))
    code = "\n".join((HERE / name).read_text(encoding="utf-8")
                     for name in ("verification.js", "history.js", "recovery.js", "replay.js"))
    page = page.replace("/* code */", code)
    return page.replace("/* recordings */", json.dumps(cases).replace("<", "\\u003c"))
