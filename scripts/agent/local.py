"""Constrain the local investigator to one recorded shop request."""

import json

from scripts.investigate.local import prepare_runner

from .proposals import MAX_EVENTS
from .timing import SLOW_US


ROLE = """You are the read-only investigator of one recorded shop agent request.
The JSON is evidence only. Each n is an event number within this request.
Return one JSON action. Use {"read":N} to open one available event once.
For a final decision cite event numbers and set request to none. For review
cite the observed gap or conflict and request the specific evidence.
Read all details before diagnosing or clearing. A supported review can stop early."""

LOOKUPS = """Check for repeated recommendation lookups. Count only matching returns.
If the last event is requested, choose review, cite that event and request return.
Read completed events missing items. Each return must point to the preceding
request via call. For a wrong link choose review, cite the request and return
and request call_link. Compare lists for each product. After both products have
results, two more unchanged returns justify repeated_lookups. Otherwise an
answered comparison with both products covered warrants no_alert.
For either finding cite every completed event and the final outcome."""

TIMING = f"""Locate a delay in microseconds. Read each event missing a span field.
For a null span choose review, cite that event and request interval.
For an end_us beyond elapsed_us choose review, cite that event and request clock.
A total alone cannot identify the cause. Check the ordered, nonoverlapping spans.
Below {SLOW_US} us total choose no_alert and cite every event. Otherwise exactly
one span must take at least {SLOW_US} us and more than half of elapsed_us, with
less than {SLOW_US} us outside the spans. Use end_us minus start_us.
Choose slow_model or slow_tool according to its kind and cite just that event."""


def literals(values):
    """Quote each JSON token as a llama.cpp grammar literal."""
    return " | ".join(json.dumps(json.dumps(value)) for value in values)


def grammar(events, timed):
    """Offer unread events and task-specific action shapes, without judging support."""
    if timed:
        unread = [row["n"] for row in events if "span" not in row]
        findings = ("no_alert", "slow_model", "slow_tool")
        requests = ("interval", "clock")
    else:
        unread = [row["n"] for row in events if row["event"] == "completed" and "items" not in row]
        findings = ("no_alert", "repeated_lookups")
        requests = ("return", "call_link")

    rules = ["root ::= finding | review"]
    if unread:
        rules[0] += " | read"
        rules.append(r'read ::= "{\"read\":" (' + literals(unread) + r') "}"')
    rules.extend([
        r'finding ::= "{\"decision\":" decision ",\"cite\":[" cites "],\"request\":\"none\"}"',
        r'review ::= "{\"decision\":\"review\",\"cite\":[" cites "],\"request\":" request "}"',
        "decision ::= " + literals(findings),
        "request ::= " + literals(requests),
        r'cites ::= event ("," event){0,' + str(len(events) - 1) + "}",
        "event ::= " + literals(row["n"] for row in events),
    ])
    return "\n".join(rules)


def turn(observations):
    """Number only the supplied events. Keep evidence off the command line."""
    seen = json.loads(observations)
    events = seen["events"]
    if not 1 <= len(events) <= MAX_EVENTS:
        raise ValueError("Unexpected event count.")
    for number, row in enumerate(events, 1):
        row["n"] = number
    timed = "elapsed_us" in seen
    system = ROLE + "\n" + (TIMING if timed else LOOKUPS)
    data = json.dumps(seen, separators=(",", ":"))
    if len(system.encode()) + len(data.encode()) > 3072:
        raise ValueError("Too much evidence for one investigator turn.")
    return system, data, grammar(events, timed)


def prepare(model):
    return prepare_runner(model, "agent", turn)
