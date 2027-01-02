"""Package verified checkout and shop agent recordings for offline replay."""

import json
from pathlib import Path

from scripts import agent, verify_incident
from scripts.agent.evidence import RECORDINGS, VIEWS, project, read_recording
from scripts.agent.rules import apply_rule
from scripts.agent.timing import PAIR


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


def checked_finding(observations):
    report = apply_rule(observations)
    if report["failure"] or report["decision"] != report["finding"]["decision"]:
        raise ValueError(f"Check the shop agent evidence through event {len(observations['events'])}.")
    return report["finding"]


def timed_request(path):
    """Keep the original messages separate from each view's measured intervals."""
    source = read_recording(path, RECORDINGS[path])
    views = {}
    for mode in VIEWS:
        observations = project(source, mode)
        views[mode] = {
            "spans": [row.get("span") for row in observations["events"]],
            "finding": checked_finding(observations),
        }
    messages = [{k: v for k, v in row.items() if k != "span"} for row in source["events"]]
    return {**source, "events": messages, "views": views}


def agent_recordings():
    """Validate the full recordings, then assess only the events visible at each stop."""
    requests = []
    for path in (agent.EXAMPLE, agent.SECOND):
        source = read_recording(path, RECORDINGS[path])
        observations = project(source, "complete")
        findings = {}
        for end in (3, 5, 7, len(source["events"])):
            if end > len(source["events"]) or end in findings:
                continue
            findings[end] = checked_finding({**observations, "events": observations["events"][:end]})
        requests.append({**source, "findings": findings})
    timing = [timed_request(path) for path in PAIR]
    if len({r["request"] for r in requests + timing}) != 4:
        raise ValueError("The shop agent comparison needs distinct requests.")
    # The guided decisions compare a successful reference with a specific incident.
    outcomes = [r["findings"][len(r["events"])]["decision"] for r in requests]
    clocks = [r["views"]["complete"]["finding"] for r in timing]
    if (outcomes != ["no_alert", "repeated_lookups"]
            or [c["decision"] for c in clocks] != ["no_alert", "slow_model"]
            or clocks[1]["cite"] != [5]):
        raise ValueError("Review the reference and incident order for the guided cases.")
    return {"names": agent.NAMES, "requests": requests, "timing": timing}


def include_practice(page, stylesheet):
    styles = "\n".join(path.read_text(encoding="utf-8")
                       for path in (HERE / "theme.css", stylesheet, HERE / "practice.css"))
    page = page.replace("/* styles */", styles)
    return page.replace("<!-- practice -->", (HERE / "practice.html").read_text(encoding="utf-8"))


def build():
    def read(path):
        return json.loads(path.read_bytes())

    cases = recordings([read(verify_incident.EXAMPLE), read(verify_incident.PAYMENT)],
                       read(verify_incident.CONTROL))
    page = (HERE / "index.html").read_text(encoding="utf-8")
    page = include_practice(page, HERE / "replay.css")
    code = "\n".join((HERE / name).read_text(encoding="utf-8")
                     for name in ("verification.js", "history.js", "routing.js", "recovery.js",
                                  "replay.js", "timing.js", "practice.js", "agent.js"))
    page = page.replace("/* code */", code)
    page = page.replace("/* agent recordings */", json.dumps(agent_recordings()).replace("<", "\\u003c"))
    return page.replace("/* recordings */", json.dumps(cases).replace("<", "\\u003c"))
