"""Check a proposed finding against opened events in one shop request."""

from . import MAX_CALLS, TOOL
from .timing import SLOW_US, TURNS, span_bounds, total


DECISIONS = ("no_alert", "repeated_lookups", "slow_model", "slow_tool", "review")
REQUESTS = ("none", "return", "call_link", "interval", "clock")
MAX_EVENTS = MAX_CALLS * 2 + 1


def structured(action):
    """Only keep bounded, typed proposals. Never retain arbitrary reply text."""
    return (isinstance(action, dict) and action.keys() == {"decision", "cite", "request"}
            and action["decision"] in DECISIONS and action["request"] in REQUESTS
            and isinstance(action["cite"], list) and len(action["cite"]) <= MAX_EVENTS
            and all(type(n) is int and 1 <= n <= MAX_EVENTS for n in action["cite"]))


def referral(seen, request, cites):
    """A referral must identify a visible gap or contradiction."""
    events = seen["events"]
    n = max(cites)
    row = events[n - 1]
    if "products" in seen:
        if request == "return":
            return len(cites) == 1 and n == len(events) and row["event"] == "requested"
        return (request == "call_link" and cites == {n - 1, n}
                and events[n - 2]["event"] == "requested" and row["event"] == "completed"
                and "call" in row and row["call"] != events[n - 2]["call"])

    if len(cites) != 1 or "span" not in row:
        return False
    if row["span"] is None:
        return request == "interval"
    return request == "clock" and row["span"]["end_us"] > seen["elapsed_us"]


def lookup_support(seen, decision, cites):
    events = seen["events"]
    last = len(events)
    if last % 2 == 0 or events[-1]["event"] not in ("answered", "stopped"):
        return False
    # Cite each result and the outcome. The application follows each local call link.
    if cites != {*range(2, last, 2), last}:
        return False
    first = {}
    repeats = 0
    for n in range(1, last, 2):
        asked, returned = events[n - 1:n + 1]
        product = asked.get("product")
        if (asked["event"] != "requested" or returned["event"] != "completed"
                or asked["call"] != n or returned.get("call") != n
                or asked["tool"] != TOOL or returned.get("tool") != TOOL
                or product not in seen["products"] or "items" not in returned):
            return False
        if product in first and first[product] != returned["items"]:
            return False
        if len(first) == 2:
            repeats += 1
        first[product] = returned["items"]
    if len(first) != 2:
        return False
    if decision == "repeated_lookups":
        return repeats >= 2
    return decision == "no_alert" and repeats < 2 and events[-1]["event"] == "answered"


def time_support(seen, decision, cites):
    events = seen["events"]
    if tuple(row["event"] for row in events) != TURNS:
        return False
    previous = 0
    durations = {}
    try:
        elapsed = total(seen)
        for n, row in enumerate(events, 1):
            start, end = span_bounds(row, previous)
            durations[n] = end - start
            previous = end
    except ValueError:
        return False
    if previous > elapsed:
        return False
    if decision == "no_alert":
        return elapsed < SLOW_US and cites == durations.keys()
    long_calls = {n for n, duration in durations.items() if duration >= SLOW_US}
    if len(cites) != 1 or cites != long_calls or elapsed - sum(durations.values()) >= SLOW_US:
        return False
    n, = cites
    kind = events[n - 1]["span"]["kind"]
    return decision == f"slow_{kind}" and 2 * durations[n] > elapsed


def supported(proposal, seen):
    cites = set(proposal["cite"])
    if not cites or len(cites) != len(proposal["cite"]) or max(cites) > len(seen["events"]):
        return False
    if proposal["decision"] == "review":
        return referral(seen, proposal["request"], cites)
    check = lookup_support if "products" in seen else time_support
    return proposal["request"] == "none" and check(seen, proposal["decision"], cites)


def adjudicate(action, seen):
    """Apply the same release checks to direct rule findings and investigator proposals."""
    if not structured(action):
        return {"proposal": None, "decision": "review", "unsupported": False,
                "failure": "invalid action"}
    valid = supported(action, seen)
    unsupported = not valid and action["decision"] != "review"
    failure = None
    if not valid:
        failure = "unsupported diagnosis" if unsupported else "invalid referral"
    return {"proposal": action, "decision": action["decision"] if valid else "review",
            "unsupported": unsupported, "failure": failure}
