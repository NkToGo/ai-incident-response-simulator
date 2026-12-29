"""Follow the shop agent's progress on a two-product comparison."""

from pathlib import Path

from scripts.verify_baseline import identifier, require


EXAMPLE = Path(__file__).resolve().parents[2] / "cases/agent/comparison.json"
SECOND = EXAMPLE.with_name("comparison-b.json")
TOOL = "get_recommendations"
MAX_CALLS = 4
CAPTURE_SECONDS = 60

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


def outcome(row, request, results, completed):
    """Require an explicit handler error or a supported answer to close the request."""
    if row["event"] == "stopped":
        require(completed == MAX_CALLS and type(row.get("status")) is int
                and row == {"request": request, "event": "stopped", "status": 500},
                "Check the recorded handler error and preceding calls.")
        return "Shop agent stopped | Handler error 500 | No answer"

    require(completed < MAX_CALLS, "Answer exceeds the recording's execution limit.")
    require(len(results) == len(SUGGESTIONS), "Missing a product result.")
    left, right = (items for _, items in results.values())
    shared = sorted(set(left).intersection(right))
    require(row == {"request": request, "event": "answered", "shared": shared},
            "The final answer must match both tool results.")
    return f"Answered | Shared suggestion: {', '.join(NAMES[i] for i in shared)}"


def replay(record, through=None):
    """Check one serial request in message order, up to an optional observation cutoff."""
    require(isinstance(record, dict) and record.keys() == {"request", "products", "events"},
            "Expected one shop request, its products and its events.")
    request = identifier(record, "request")
    products = record["products"]
    require(products == list(SUGGESTIONS), "Check the two products in the comparison.")
    events = record["events"]
    require(isinstance(events, list) and events, "Check the event count.")
    if through is not None:
        require(type(through) is int and 1 <= through <= len(events), "Cutoff outside the recording.")
        events = events[:through]

    calls = set()
    pending = None
    completed = 0
    results = {}
    closed = False
    lines = [f"Shop agent | Request {request} | Compare recommendations for two telescopes"]
    for number, row in enumerate(events, 1):
        require(isinstance(row, dict) and row.get("request") == request,
                "Check for an unrelated request.")
        if row.get("event") in ("answered", "stopped"):
            require(number == len(events) and pending is None, "Check the end of the request.")
            lines.append(f"{number}. {outcome(row, request, results, completed)}")
            closed = True
            break

        call = identifier(row, "call")
        common = {"request": request, "call": call, "tool": TOOL}
        if pending is None:
            require(len(calls) < MAX_CALLS, "Too many calls for this recording.")
            require(call != request and call not in calls, "Repeated call identifier.")
            product = row.get("product")
            require(product in products and row == {**common, "event": "requested", "product": product},
                    "Expected a lookup for a product in this comparison.")
            calls.add(call)
            pending = (call, product)
            lines.append(f"{number}. Requested {call} | {TOOL} | {NAMES[product]} ({product})")
            if product in results:
                lines[-1] += f" | Already covered at event {results[product][0]}"
        else:
            expected, product = pending
            require(call == expected, "Return does not match the outstanding call.")
            require(row == {**common, "event": "completed", "items": SUGGESTIONS[product]},
                    "Check the matching tool return and its items.")
            completed += 1
            pending = None
            names = ", ".join(NAMES[i] for i in row["items"])
            lines.append(f"{number}. Completed {call} | {NAMES[product]} | {names}")
            first, items = results.setdefault(product, (number, row["items"]))
            if first != number and items == row["items"]:
                lines[-1] += f" | Same items as event {first}"

    lines.append(f"{len(calls)} requested | {completed} completed | "
                 f"{len(results)} of {len(products)} products covered")
    if completed > len(results):
        lines.append("Repeated results added no new items. Check whether a refresh was needed.")
    if not closed:
        if pending is not None:
            missing = f"Look for the return for call {pending[0]}. Completion is unconfirmed."
        elif len(results) < len(products):
            missing = "Look for the next product lookup."
        else:
            missing = "Check the next agent event to see whether the shopper received an answer."
        require(through is not None, missing)
        lines.append(missing)
    return "\n".join(lines)
