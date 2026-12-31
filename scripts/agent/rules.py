"""Run simple repetition and timing checks on the recorded shop requests."""

import argparse
import json
import sys

from . import TOOL
from .evidence import RECORDINGS, VIEWS, open_detail, project, read_recording, split_details
from .proposals import adjudicate
from .timing import SLOW_US, TURNS, span_bounds, total


def finding(decision, cite, reason, follow_up=None, *, request="none"):
    return {"decision": decision, "cite": list(cite), "request": request,
            "reason": reason, "follow_up": follow_up}


def repetition(observations, inspect=None):
    """Count unchanged returns only after the comparison has both products."""
    products = set(observations.get("products", []))
    if len(products) != 2:
        return finding("review", [], "The comparison task is unclear.",
                       "Confirm which two products the shopper requested.", request="products")
    events = observations.get("events", [])
    first = {}
    returns = []
    repeats = []
    pending = None
    outcome = None
    for n, event in enumerate(events, 1):
        kind = event.get("event")
        if kind == "requested" and pending is None:
            if (type(event.get("call")) is not int or event["call"] != n or event.get("tool") != TOOL
                    or event.get("product") not in products):
                return finding("review", [n], "The lookup does not match the comparison.",
                               "Check the call reference, tool and product.", request="lookup")
            pending = event
        elif kind == "completed" and pending is not None:
            if inspect is not None:
                event = inspect(n)
            if (type(event.get("call")) is not int or event["call"] != pending["call"]
                    or event.get("tool") != pending["tool"]):
                return finding("review", [n - 1, n], "The return does not match the outstanding call.",
                               f"Check which call produced the return at event {n}.", request="call_link")
            product = pending["product"]
            items = event.get("items")
            if not isinstance(items, list):
                return finding("review", [n], "The returned items are missing.",
                               f"Get the recommendation list for event {n}.", request="items")
            if product in first:
                earlier, previous = first[product]
                if previous != items:
                    return finding("review", [earlier, n], "The same product returned different items.",
                                   "Check whether the recommendations changed between lookups.",
                                   request="changes")
                if first.keys() == products:
                    repeats.append((earlier, n))
            else:
                first[product] = (n, items)
            returns.append(n)
            pending = None
        elif kind in ("answered", "stopped") and n == len(events) and pending is None:
            outcome = kind
        else:
            return finding("review", [n], "The call sequence is inconsistent.",
                           "Check the request and return order.", request="sequence")
    if pending:
        return finding("review", [len(events)], "The last lookup has no confirmed return.",
                       f"Get the return for the call requested at event {len(events)}.", request="return")
    if not outcome or first.keys() != products:
        return finding("review", returns, "The comparison is incomplete.",
                       "Check both product results and the final agent event.", request="outcome")
    if len(repeats) >= 2:
        matches = " and ".join(f"event {n} matched event {earlier}" for earlier, n in repeats)
        return finding("repeated_lookups", returns + [len(events)],
                       f"Both products already had results. Then {matches}.",
                       "Check why the agent kept requesting recommendations.")
    if outcome == "stopped":
        return finding("review", [len(events)], "The agent stopped without enough evidence of repeats.",
                       "Inspect the handler error.", request="handler")
    detail = ("The agent answered after one extra lookup returned the same items." if repeats
              else "The agent answered once both products had results.")
    return finding("no_alert", returns + [len(events)], detail)


def timing(observations, inspect=None):
    """Require one long call that accounts for most of a complete serial request."""
    events = observations.get("events", [])
    try:
        elapsed = total(observations)
    except ValueError:
        return finding("review", [], "The handler time is missing or invalid.",
                       "Get the measured handler duration.", request="duration")
    if tuple(e.get("event") for e in events) != TURNS:
        return finding("review", [], "The timing sequence is incomplete or out of order.",
                       "Get the ordered model and tool events for this request.", request="sequence")
    previous = 0
    calls = []
    for n, event in enumerate(events, 1):
        if inspect is not None:
            event = inspect(n)
        if event.get("span") is None:
            return finding("review", [n], "The measured interval is missing.",
                           f"Get the start and end times for event {n}.", request="interval")
        try:
            start, end = span_bounds(event, previous)
        except ValueError as error:
            return finding("review", [n], "The interval is invalid.", str(error), request="interval")
        if end > elapsed:
            return finding("review", [n], "The interval ends after the handler returned.",
                           "Reconcile the event clock with the handler duration.", request="clock")
        calls.append((n, event["span"]["kind"], end - start))
        previous = end

    all_events = range(1, len(events) + 1)
    if elapsed < SLOW_US:
        return finding("no_alert", all_events,
                       f"The handler took {elapsed/1000:.3f} ms, below {SLOW_US/1000:g} ms.")
    other = elapsed - sum(duration for _, _, duration in calls)
    if other >= SLOW_US:
        return finding("review", all_events, f"{other/1000:.3f} ms fell outside the calls.",
                       "Get a breakdown of setup and gaps between calls.", request="gaps")
    long_calls = [call for call in calls if call[2] >= SLOW_US]
    if len(long_calls) != 1 or 2 * long_calls[0][2] <= elapsed:
        return finding("review", all_events, "No single call clearly accounts for the wait.",
                       "Check the distribution across calls and other handler work.", request="breakdown")
    number, kind, duration = long_calls[0]
    return finding(f"slow_{kind}", [number],
                   f"The {kind} call took {duration/1000:.3f} ms of {elapsed/1000:.3f} ms.",
                   f"Inspect the {kind} call at event {number}.")


def apply_rule(observations):
    return check_snapshot(*split_details(observations))


def check_snapshot(seen, checks):
    """Open optional records at the point of use, independently of the final citations."""
    inspections = []

    def inspect(n):
        event = open_detail(seen, checks, n)
        inspections.append(n)
        return event

    rule = timing if "elapsed_us" in seen else repetition
    result = rule(seen, inspect)
    proposal = {key: result[key] for key in ("decision", "cite", "request")}
    return {"rule": rule.__name__, "observations": seen, "inspections": inspections,
            "finding": result, **adjudicate(proposal, seen)}


def reports(view="complete"):
    results = []
    for path, digest in RECORDINGS.items():
        record = read_recording(path, digest)
        results.append({"request": record["request"], **apply_rule(project(record, view))})
    return results


def describe(report):
    result = report["finding"]
    label = report["decision"].replace("_", " ").capitalize()
    if report["decision"] in ("slow_model", "slow_tool"):
        label += " call"
    lines = [f"{report['request']} | {report['rule'].capitalize()} | {label}"]
    lines.append("  Inspected events " + (", ".join(map(str, report["inspections"])) or "none"))
    if report["failure"]:
        lines.append(f"  Blocked | {report['failure']}")
        return "\n".join(lines)
    if result["cite"]:
        prefix = "event" if len(result["cite"]) == 1 else "events"
        lines.append(f"  Cited {prefix} {', '.join(map(str, result['cite']))} | {result['reason']}")
    else:
        lines.append(f"  {result['reason']}")
    if result["follow_up"]:
        lines.append(f"  {result['follow_up']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--view", choices=VIEWS, default="complete")
    parser.add_argument("--json", action="store_true", help="Include the observations for each finding")
    args = parser.parse_args()
    try:
        results = reports(args.view)
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        title = "Complete recordings" if args.view == "complete" else f"Constructed {args.view} view"
        print(f"Shop agent | Scripted responses | {title}\n")
        print("\n\n".join(map(describe, results)))
    if any(row["failure"] for row in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
