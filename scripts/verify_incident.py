"""Compare recorded checkout failures with a separate healthy control."""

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
PAYMENT = EXAMPLE.parents[1] / "payment/checkout.json"
CONFIGURED = "payment:50051"


def check_log(log):
    require(isinstance(log, dict) and log.get("service") == "checkout"
            and log.get("event") == "failed to charge card"
            and log.get("server.address") == CONFIGURED,
            "Check the failure log and the deployment's payment address.")


def check_routing(dial, host, trace, checkout_id):
    require(isinstance(host, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9-]{0,62}", host),
            "Request the failed DNS lookup from the Charge span.")
    require(isinstance(dial, dict) and dial.keys() == {"trace", "span", "target"}
            and dial["trace"] == trace and dial["span"] == checkout_id
            and isinstance(dial["target"], str), "Request the dial target for this checkout.")
    name, _, port = dial["target"].partition(":")
    require(name.lower() == host.lower() and re.fullmatch("[0-9]{1,5}", port)
            and 0 < int(port) <= 65535, "The dial target and DNS lookup do not agree.")
    require(name.lower() != CONFIGURED.partition(":")[0],
            "The lookup does not establish a different host.")


def check_payment(logs, server, handler, trace, call_id, error):
    require(error == "Invalid token", "Missing or unsupported Charge error.")
    server_id = identifier(server, "span")
    handler_id = identifier(handler, "span")
    require(server == {
        "trace": trace, "span": server_id, "parent": call_id, "service": "payment",
        "kind": "server", "operation": "Charge", "error": error,
    }, "Request the payment server span for this Charge call.")
    require(handler == {
        "trace": trace, "span": handler_id, "parent": server_id, "service": "payment",
        "kind": "internal", "operation": "charge", "synthetic": "test", "error": error,
    }, "Check the payment handler and its error.")
    context = {"service": "payment", "trace": trace, "span": server_id}
    require(logs == [
        {**context, "event": "Charge request received"},
        {**context, "event": "Payment request failed", "error": error},
    ], "Request the receipt and error logs for this payment span.")


def verify(evidence):
    """Correlate the failure with a failed lookup or a positive payment receipt."""
    fields = {"receipt", "spans", "log", "metric"}
    require(isinstance(evidence, dict) and fields <= evidence.keys(),
            "Expected the request, trace, failure log and call metric.")
    receipt = evidence["receipt"]
    require(isinstance(receipt, dict) and receipt.keys() == {"trace", "span", "grpc"}
            and type(receipt["grpc"]) is int and receipt["grpc"] == 13,
            "Expected a failed PlaceOrder response.")
    trace = identifier(receipt, "trace")
    client = identifier(receipt, "span")
    spans = evidence["spans"]
    require(isinstance(spans, list) and len(spans) in (2, 4) and all(isinstance(s, dict) for s in spans),
            "Check for missing spans, retries or conflicting payment records.")
    checkout, charge = spans[:2]
    checkout_id = identifier(checkout, "span")
    call_id = identifier(charge, "span")
    ids = {identifier(row, "span") for row in spans}
    require(len(ids) == len(spans) and client not in ids, "Repeated span identifier.")
    require(type(checkout.get("grpc")) is int and checkout == {
        "trace": trace, "span": checkout_id, "parent": client, "service": "checkout",
        "kind": "server", "operation": "PlaceOrder", "grpc": 13, "synthetic": "test",
    }, "Check the synthetic request and its checkout span.")
    status = charge.get("grpc")
    require(type(status) is int and status in (2, 14), "Check the Charge result.")
    if status == 14:
        require(len(spans) == 2 and evidence.keys() == fields | {"dial"},
                "Check for a missing dial target or conflicting payment records.")
        detail = {"lookup_failed": charge.get("lookup_failed")}
        check_routing(evidence["dial"], detail["lookup_failed"], trace, checkout_id)
    else:
        require(len(spans) == 4 and evidence.keys() == fields | {"payment_logs"},
                "Request the linked payment spans and logs.")
        detail = {"error": charge.get("error")}
        check_payment(evidence["payment_logs"], spans[2], spans[3], trace, call_id, detail["error"])
    require(charge == {
        "trace": trace, "span": call_id, "parent": checkout_id, "service": "checkout",
        "kind": "client", "operation": "Charge", "grpc": status, **detail,
    }, "Check the outgoing Charge call and its parent.")

    log = evidence["log"]
    check_log(log)
    require(type(log.get("grpc")) is int and log == {
        "service": "checkout", "trace": trace, "span": checkout_id, "grpc": status,
        "event": "failed to charge card", "server.address": CONFIGURED,
    }, "The checkout log does not match the failed call.")
    metric = evidence["metric"]
    require(isinstance(metric, dict) and type(metric.get("count")) is int
            and type(metric.get("grpc")) is int and metric == {
                "service": "checkout", "name": "rpc.client.duration", "operation": "Charge",
                "grpc": status, "count": 1, "exemplar": {"trace": trace, "span": call_id},
            }, "Check the failed call count and the trace sample attached to it.")


def log_summary(evidence):
    log = evidence.get("log") if isinstance(evidence, dict) else None
    check_log(log)
    return f"Checkout log | {log['event']} | server.address={log['server.address']}"


def compare(recordings, control=None, *, log_only=False):
    if log_only:
        lines = [f"Attempt {i} | {log_summary(item)}" for i, item in enumerate(recordings, 1)]
        lines.append("Review | The configured address alone cannot identify the destination.")
        return "\n".join(lines)
    verify_control(control)
    healthy = control["receipt"]["trace"]
    lines = [f"Healthy | {healthy} | Payment received Charge. Test order completed."]
    seen = set()
    for i, evidence in enumerate(recordings, 1):
        verify(evidence)
        trace = evidence["receipt"]["trace"]
        require(trace != healthy, "Use a separate healthy control.")
        require(trace not in seen, "Use separate failed requests.")
        seen.add(trace)
        lines.extend(["", f"Attempt {i} | {trace} | PlaceOrder returned Internal (13).",
                      log_summary(evidence),
                      "Checkout metric | One failed Charge call linked to the client span."])
        charge = evidence["spans"][1]
        if "lookup_failed" in charge:
            target = evidence["dial"]["target"]
            lines.extend([
                f"gRPC client | dial target={target}",
                f"Charge span | lookup failed for {charge['lookup_failed']} | Unavailable (14)",
                f"Check routing | Find out why checkout selected {target} instead of {CONFIGURED}.",
            ])
        else:
            server, handler = evidence["spans"][2:]
            lines.extend([
                f"Charge span | {charge['span']} | Unknown (2) | {charge['error']}",
                f"Payment | {server['span']} | {evidence['payment_logs'][0]['event']}.",
                f"Check payment handling | Handler {handler['span']} reported '{handler['error']}'.",
            ])
    return "\n".join(lines)


def report(evidence, control=None, *, log_only=False):
    return compare([evidence], control, log_only=log_only)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recordings", type=Path, nargs="*", default=[EXAMPLE, PAYMENT],
                        help="Failed checkouts to replay (default: both recorded failures)")
    parser.add_argument("--control", type=Path, default=CONTROL, help="Separate healthy recording")
    parser.add_argument("--log-only", action="store_true", help="Show just the two shared log fields")
    args = parser.parse_args()
    try:
        recordings = [json.loads(path.read_text(encoding="utf-8-sig")) for path in args.recordings]
        control = None if args.log_only else json.loads(args.control.read_text(encoding="utf-8-sig"))
        print(compare(recordings, control, log_only=args.log_only))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
