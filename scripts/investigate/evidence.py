"""Build a request-scoped view of a recorded synthetic checkout."""

import hashlib
import json

from scripts import verify_incident


RECORDINGS = {
    1: (verify_incident.EXAMPLE, "0733dbaecabf7d73cea941ea69cd7b4c3abd87949f160815072a0b3e6b7a709f"),
    2: (verify_incident.PAYMENT, "43a1e71b3266b748183c63a959eb284ed2c44d1a2f2986034802f0db6b382806"),
}
VIEWS = ("complete", "no-charge", "no-support", "conflict", "alert-only")
CHECKS = ("charge", "dial", "payment")


def project(record):
    """Validate all joins before removing identifiers and selecting fields."""
    verify_incident.verify(record)
    checkout, call = record["spans"][:2]
    log = record["log"]
    groups = {
        "checkout": {
            "PlaceOrder": checkout["grpc"],
            "response": record["receipt"]["grpc"],
            "event": log["event"],
            "server.address": log["server.address"],
        },
        "charge": {
            "grpc": call["grpc"],
            "metric_count": record["metric"]["count"],
            "metric_grpc": record["metric"]["grpc"],
        },
    }
    if "dial" in record:
        groups["charge"]["lookup_failed"] = call["lookup_failed"]
        groups["dial"] = {"target": record["dial"]["target"]}
    else:
        server, handler = record["spans"][2:]
        received, warning = record["payment_logs"]
        groups["charge"]["error"] = call["error"]
        groups["payment"] = {
            "server_error": server["error"],
            "handler_error": handler["error"],
            "receipt": received["event"],
            "warning": warning["event"],
            "warning_error": warning["error"],
        }
    return groups


def evidence(order, view):
    """Apply controlled changes to the projection, never to the source recording."""
    path, digest = RECORDINGS[order]
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Recording differs from its pinned copy.")
    groups = project(json.loads(data))
    if view == "alert-only":
        return {"checkout": groups["checkout"]}
    if view == "no-charge":
        del groups["charge"]
    elif view == "no-support":
        groups.pop("dial", None)
        groups.pop("payment", None)
    elif view == "conflict":
        if "dial" in groups:
            groups["dial"]["target"] = groups["checkout"]["server.address"]
        else:
            groups["payment"]["warning_error"] = "Request cancelled"
    elif view != "complete":
        raise ValueError("Unknown evidence selection.")
    return groups
