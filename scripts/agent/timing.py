"""Compare the time spent on two shop requests with the same task."""

import argparse
import json
from pathlib import Path
import sys

from scripts.verify_baseline import identifier, require

from . import CAPTURE_SECONDS, EXAMPLE, NAMES, SUGGESTIONS, replay, unique_fields


PAIR = (EXAMPLE.with_name("timing-a.json"), EXAMPLE.with_name("timing-b.json"))
TURNS = ("requested", "completed", "requested", "completed", "answered")
SLOW_US = 500_000


def request_id(record):
    fields = {"request", "products", "events", "elapsed_us"}
    require(isinstance(record, dict) and record.keys() <= fields
            and record.get("products") == list(SUGGESTIONS), "Check the comparison request.")
    return identifier(record, "request")


def microseconds(value):
    require(type(value) is int and 0 <= value <= CAPTURE_SECONDS * 1_000_000,
            "Invalid time within this capture.")
    return value


def total(record):
    duration = microseconds(record.get("elapsed_us"))
    require(duration > 0, "Missing handler duration.")
    return duration


def span_bounds(event, previous):
    """Validate one serial interval using the role of its message."""
    span = event.get("span")
    kind = "tool" if event["event"] == "completed" else "model"
    require(isinstance(span, dict) and span.keys() == {"kind", "start_us", "end_us"}
            and span["kind"] == kind, "Check the timing source for this event.")
    start, end = microseconds(span["start_us"]), microseconds(span["end_us"])
    require(previous <= start < end, "Check for overlapping or reversed intervals.")
    return start, end


def intervals(record, through=None):
    """Match one span to each visible message and verify the serial timeline."""
    request = request_id(record)
    limit = len(TURNS) if through is None else through
    require(type(limit) is int and 1 <= limit <= len(TURNS), "Cutoff outside the comparison.")
    full = limit == len(TURNS)
    rows = record.get("events")
    require(isinstance(rows, list) and len(rows) >= limit and (not full or len(rows) == limit),
            "Check the number of recorded events.")
    events = []
    durations = []
    previous = 0
    for index, row in enumerate(rows[:limit]):
        require(isinstance(row, dict) and row.get("event") == TURNS[index],
                "Check the recorded turn order.")
        start, end = span_bounds(row, previous)
        event = row.copy()
        del event["span"]
        if event["event"] == "requested":
            require(event.get("product") == record["products"][index // 2],
                    "The lookups must cover the same products in order.")
        events.append(event)
        durations.append(end - start)
        previous = end

    replay(dict(request=request, products=record["products"], events=events), through)
    if full:
        require(previous <= total(record), "An interval exceeds the handler duration.")
    return durations


def describe_change(first, second, left, right):
    """Compare disjoint calls and one remainder, excluding the subtotals."""
    if sum(left) == sum(right):
        return "The requests took the same total time."
    longer = second
    if sum(left) > sum(right):
        longer = first
        left, right = right, left
    changes = [y - x for x, y in zip(left, right, strict=True)]
    extra = max(changes)
    if changes.count(extra) > 1:
        return "Several components share the largest increase. Review the individual times."
    i = changes.index(extra)
    source = "other handler time"
    if i < len(TURNS):
        source = f"event {i + 1} ({longer['events'][i]['span']['kind']})"
    return f"Largest increase in {longer['request']} | {source} | {extra / 1000:.3f} ms"


def compare(first, second, *, through=None, totals_only=False):
    """Show only the selected evidence, with changes in milliseconds."""
    a, b = request_id(first), request_id(second)
    require(a != b, "Select two distinct shop requests.")
    lines = ["Shop agent | Scripted responses | Times in milliseconds",
             f"{'Request':<39} {a:>12} {b:>12} {'Change':>11}"]

    def row(label, left, right):
        lines.append(f"{label:<39} {left/1000:12.3f} {right/1000:12.3f} {(right-left)/1000:+11.3f}")

    if totals_only:
        require(through is None, "Select either totals or a cutoff.")
        row("Handler total", total(first), total(second))
        lines.append("The totals alone cannot locate a delay. Check the individual calls.")
        return "\n".join(lines)

    left, right = intervals(first, through), intervals(second, through)
    for i, (x, y) in enumerate(zip(left, right, strict=True)):
        event = first["events"][i]
        if event["event"] == "requested":
            label = f"Model asks about {NAMES[event['product']]}"
        elif event["event"] == "completed":
            label = "Tool returns suggestions"
        else:
            label = "Model answers the shopper"
        row(f"{i + 1}. {label}", x, y)

    if len(left) < len(TURNS):
        lines.append(f"Per request | {(len(left) + 1) // 2} requested | {len(left) // 2} completed")
        if len(left) % 2:
            lines.append("Completion of the last lookup is unconfirmed.")
        lines.append("Check the remaining events before attributing the delay.")
        return "\n".join(lines)

    lines.append("")
    row("Model calls", sum(left[::2]), sum(right[::2]))
    row("Tool calls", sum(left[1::2]), sum(right[1::2]))
    totals = total(first), total(second)
    other = totals[0] - sum(left), totals[1] - sum(right)
    row("Other handler time", *other)
    row("Handler total", *totals)
    shared = ", ".join(NAMES[item] for item in first["events"][-1]["shared"])
    lines.append(f"Both requests completed two lookups and answered {shared}.")
    lines.append(describe_change(first, second, left + [other[0]], right + [other[1]]))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recordings", type=Path, nargs="*",
                        help="Two timed recordings in comparison order")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--totals-only", action="store_true", help="Hide individual calls")
    view.add_argument("--through", type=int, help="Stop after this many events in each request")
    args = parser.parse_args()
    paths = args.recordings or PAIR
    if len(paths) != 2:
        parser.error("Provide two recordings or use the included pair.")
    try:
        records = [json.loads(p.read_bytes(), object_pairs_hook=unique_fields) for p in paths]
        print(compare(*records, through=args.through, totals_only=args.totals_only))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
