"""Build request-local observations from the four recorded shop tasks."""

from copy import deepcopy
import hashlib
import json

from . import EXAMPLE, SECOND, replay, unique_fields
from .timing import PAIR, intervals


RECORDINGS = {
    EXAMPLE: "a71fe48cad24ceeeda828c879001c81ca43a966e61cf917b9915b67152a3f603",
    SECOND: "bc8c9af53904af19d2e80e2fa832c00e22009c9a6cddc76232419cbf89a52b43",
    PAIR[0]: "94d3e1ecd62f212e11fc30a0ec6bb2fb519310f82dcebd98aec168cca93bcee3",
    PAIR[1]: "a9b4d5db7e850b14e4ccf7ace467ca95b9efd079f518718027791b81c7b481fc",
}
VIEWS = ("complete", "incomplete", "conflict")


def split_details(observations):
    """Give each method the same initial events and one optional record per read."""
    seen = deepcopy(observations)
    checks = {}
    for n, row in enumerate(seen["events"], 1):
        if "elapsed_us" in seen:
            checks[n] = {"span": row.pop("span", None)}
        elif row["event"] == "completed":
            checks[n] = {key: row.pop(key) for key in ("call", "tool", "items")}
    return seen, checks


def open_detail(seen, checks, n):
    """Reveal a return or interval once. A missing interval becomes explicit on read."""
    if type(n) is not int or n not in checks:
        raise ValueError("Unavailable or repeated event number.")
    event = seen["events"][n - 1]
    event.update(checks.pop(n))
    return event


def read_recording(path, digest):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Recording differs from its pinned copy.")
    return json.loads(data, object_pairs_hook=unique_fields)


def project(record, view):
    """Check the original joins first. Only the projected copy can change."""
    if view not in VIEWS:
        raise ValueError("Unknown evidence selection.")

    if "elapsed_us" in record:
        intervals(record)
        events = [{"event": e["event"], "span": e["span"].copy()} for e in record["events"]]
        if view == "incomplete":
            del events[-1]["span"]
        elif view == "conflict":
            events[-1]["span"]["end_us"] = record["elapsed_us"] + 1
        return {"elapsed_us": record["elapsed_us"], "events": events}

    replay(record)
    events = []
    calls = {}
    for number, row in enumerate(record["events"], 1):
        event = {"event": row["event"]}
        if row["event"] == "requested":
            # Use the requesting event number as the local reference for both messages.
            calls[row["call"]] = number
            event.update(call=number, tool=row["tool"], product=row["product"])
        elif row["event"] == "completed":
            event.update(call=calls[row["call"]], tool=row["tool"], items=row["items"].copy())
        events.append(event)

    if view == "incomplete":
        events = events[:-2]  # Stop after the last request, before its return and the outcome.
    elif view == "conflict":
        events[-2]["call"] = events[1]["call"]
    return {"products": record["products"].copy(), "events": events}
