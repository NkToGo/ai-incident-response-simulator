"""Replay a two-product comparison made by the shop agent."""

from pathlib import Path

from scripts.verify_baseline import identifier, require


EXAMPLE = Path(__file__).resolve().parents[2] / "cases/agent/comparison.json"
TOOL = "get_recommendations"

# The demo supplies the product IDs. These two recommendation lists are constructed.
SUGGESTIONS = {
    "66VCHSJNUP": ["L9ECAV7KIM", "LS4PSXUNUM"],
    "1YMWWN1N4O": ["L9ECAV7KIM", "0PUK6V6EV0"],
}
NAMES = {
    "66VCHSJNUP": "Starsense Explorer",
    "1YMWWN1N4O": "Eclipsmart Travel",
    "L9ECAV7KIM": "Lens Cleaning Kit",
    "LS4PSXUNUM": "Red Flashlight",
    "0PUK6V6EV0": "Solar System Color Imager",
}


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Repeated field in recording.")
    return dict(pairs)


def replay(record, through=None):
    """Check the serial control in message order, up to an optional observation cutoff."""
    require(isinstance(record, dict) and record.keys() == {"request", "products", "events"},
            "Expected one shop request, its products and its events.")
    request = identifier(record, "request")
    products = record["products"]
    require(products == list(SUGGESTIONS), "Check the two products in the comparison.")
    events = record["events"]
    last = 2 * len(products) + 1
    require(isinstance(events, list) and 0 < len(events) <= last, "Check the event count.")
    if through is not None:
        require(type(through) is int and 1 <= through <= len(events), "Cutoff outside the recording.")
        events = events[:through]

    calls = set()
    pending = None
    results = []
    lines = [f"Shop agent | Request {request} | Compare recommendations for two telescopes"]
    for number, row in enumerate(events, 1):
        require(isinstance(row, dict) and row.get("request") == request,
                "Check for an unrelated request.")
        if number == last:
            shared = sorted(set(results[0]).intersection(results[1]))
            require(row == {"request": request, "event": "answered", "shared": shared},
                    "The final answer must match both tool results.")
            lines.append(f"{number}. Answered | Shared suggestion: {', '.join(NAMES[i] for i in shared)}")
            continue

        call = identifier(row, "call")
        common = {"request": request, "call": call, "tool": TOOL}
        product = products[len(results)]
        if pending is None:
            require(call != request and call not in calls, "Repeated call identifier.")
            require(row == {**common, "event": "requested", "product": product},
                    "Expected the next product lookup.")
            calls.add(call)
            pending = call
            lines.append(f"{number}. Requested {call} | {TOOL} | {NAMES[product]} ({product})")
        else:
            require(call == pending, "Return does not match the outstanding call.")
            require(row == {**common, "event": "completed", "items": SUGGESTIONS[product]},
                    "Check the matching tool return and its items.")
            results.append(row["items"])
            pending = None
            names = ", ".join(NAMES[i] for i in row["items"])
            lines.append(f"{number}. Completed {call} | {names}")

    lines.append(f"{len(calls)} requested | {len(results)} completed")
    if len(events) < last:
        if pending is not None:
            missing = f"Look for the return for call {pending}. Completion is unconfirmed."
        elif len(results) < len(products):
            missing = "Look for the next product lookup."
        else:
            missing = "Look for the final comparison from the agent."
        require(through is not None, missing)
        lines.append(missing)
    return "\n".join(lines)
