"""Compare a recorded failed checkout with a separate healthy control."""

import argparse
import json
from pathlib import Path
import re
import sys

if __package__:
    from .verify_baseline import EXAMPLE as CONTROL, identifier, require, verify as verify_control
else:
    from verify_baseline import EXAMPLE as CONTROL, identifier, require, verify as verify_control


EXAMPLE = Path(__file__).resolve().parents[1] / "cases/routing/checkout.json"
CONFIGURED = "payment:50051"


def check_log(log):
    require(isinstance(log, dict) and log.get("service") == "checkout"
            and log.get("event") == "failed to charge card"
            and log.get("server.address") == CONFIGURED,
            "Check the failure log and the deployment's payment address.")


def verify(evidence):
    """Require positive, correlated evidence of a lookup for a different host."""
    require(isinstance(evidence, dict)
            and evidence.keys() == {"receipt", "spans", "log", "dial", "metric"},
            "Expected the request, trace, failure log, dial target and call metric.")
    receipt = evidence["receipt"]
    require(isinstance(receipt, dict) and receipt.keys() == {"trace", "span", "grpc"}
            and type(receipt["grpc"]) is int and receipt["grpc"] == 13,
            "Expected a failed PlaceOrder response.")
    trace = identifier(receipt, "trace")
    client = identifier(receipt, "span")
    spans = evidence["spans"]
    require(isinstance(spans, list) and len(spans) == 2 and all(isinstance(s, dict) for s in spans),
            "Check for missing spans, retries or conflicting payment records.")
    checkout, charge = spans
    checkout_id = identifier(checkout, "span")
    call_id = identifier(charge, "span")
    require(len({client, checkout_id, call_id}) == 3, "Repeated span identifier.")
    require(type(checkout.get("grpc")) is int and checkout == {
        "trace": trace, "span": checkout_id, "parent": client, "service": "checkout",
        "kind": "server", "operation": "PlaceOrder", "grpc": 13, "synthetic": "test",
    }, "Check the synthetic request and its checkout span.")
    host = charge.get("lookup_failed")
    require(isinstance(host, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9-]{0,62}", host),
            "Request the failed DNS lookup from the Charge span.")
    require(type(charge.get("grpc")) is int and charge == {
        "trace": trace, "span": call_id, "parent": checkout_id, "service": "checkout",
        "kind": "client", "operation": "Charge", "grpc": 14, "lookup_failed": host,
    }, "Check the outgoing Charge call and its parent.")

    log = evidence["log"]
    check_log(log)
    require(type(log.get("grpc")) is int and log == {
        "service": "checkout", "trace": trace, "span": checkout_id, "grpc": 14,
        "event": "failed to charge card", "server.address": CONFIGURED,
    }, "The checkout log does not match the failed call.")
    dial = evidence["dial"]
    require(isinstance(dial, dict) and dial.keys() == {"trace", "span", "target"}
            and dial["trace"] == trace and dial["span"] == checkout_id
            and isinstance(dial["target"], str), "Request the dial target for this checkout.")
    name, _, port = dial["target"].partition(":")
    require(name.lower() == host.lower() and re.fullmatch("[0-9]{1,5}", port)
            and 0 < int(port) <= 65535, "The dial target and DNS lookup do not agree.")
    require(name.lower() != CONFIGURED.partition(":")[0],
            "The lookup does not establish a different host.")
    metric = evidence["metric"]
    require(isinstance(metric, dict) and type(metric.get("count")) is int
            and type(metric.get("grpc")) is int and metric == {
                "service": "checkout", "name": "rpc.client.duration", "operation": "Charge",
                "grpc": 14, "count": 1, "exemplar": {"trace": trace, "span": call_id},
            }, "Check the failed call count and the trace sample attached to it.")


def report(evidence, control=None, *, log_only=False):
    log = evidence.get("log") if isinstance(evidence, dict) else None
    check_log(log)
    summary = f"Checkout log | {log['event']} | server.address={log['server.address']}"
    if log_only:
        return summary + "\nReview | The configured address alone cannot identify the destination."

    verify(evidence)
    verify_control(control)
    trace = evidence["receipt"]["trace"]
    require(trace != control["receipt"]["trace"], "Use a separate healthy control.")
    target = evidence["dial"]["target"]
    host = evidence["spans"][1]["lookup_failed"]
    return "\n".join([
        f"Healthy | {control['receipt']['trace']} | Payment received Charge. Test order completed.",
        f"Failed  | {trace} | PlaceOrder returned Internal (13).",
        summary,
        f"gRPC client | dial target={target}",
        f"Charge span | lookup failed for {host} | Unavailable (14)",
        "Checkout metric | One failed Charge call with a sample linked to this span.",
        f"Check routing | Find out why checkout selected {target} instead of {CONFIGURED}.",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="?", default=EXAMPLE)
    parser.add_argument("--control", type=Path, default=CONTROL, help="Separate healthy recording")
    parser.add_argument("--log-only", action="store_true", help="Show just the two shared log fields")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.recording.read_text(encoding="utf-8-sig"))
        control = None if args.log_only else json.loads(args.control.read_text(encoding="utf-8-sig"))
        print(report(evidence, control, log_only=args.log_only))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
