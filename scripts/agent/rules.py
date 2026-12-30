"""Run simple repetition and timing checks on the recorded shop requests."""

import argparse
import json
import sys

from . import TOOL
from .evidence import RECORDINGS, VIEWS, project, read_recording
from .timing import TURNS, span_bounds, total


SLOW_US = 500_000


def finding(decision, cite, reason, follow_up=None):
    return {"decision": decision, "cite": list(cite), "reason": reason, "follow_up": follow_up}


def repetition(observations):
    """Count unchanged returns only after the comparison has both products."""
    products = set(observations.get("products", []))
    if len(products) != 2:
        return finding("review", [], "The comparison task is unclear.",
                       "Confirm which two products the shopper requested.")
    events = observations.get("events", [])
    first = {}
    repeats = []
    pending = None
    outcome = None
    for n, event in enumerate(events, 1):
        kind = event.get("event")
        if kind == "requested" and pending is None:
            if (type(event.get("call")) is not int or event["call"] != n or event.get("tool") != TOOL
                    or event.get("product") not in products):
                return finding("review", [n], "The lookup does not match the comparison.",
                               "Check the call reference, tool and product.")
            pending = event
        elif kind == "completed" and pending is not None:
            if (type(event.get("call")) is not int or event["call"] != pending["call"]
                    or event.get("tool") != pending["tool"]):
                return finding("review", [n - 1, n], "The return does not match the outstanding call.",
                               f"Check which call produced the return at event {n}.")
            product = pending["product"]
            items = event.get("items")
            if not isinstance(items, list):
                return finding("review", [n], "The returned items are missing.",
                               f"Get the recommendation list for event {n}.")
            if product in first:
                earlier, previous = first[product]
                if previous != items:
                    return finding("review", [earlier, n], "The same product returned different items.",
                                   "Check whether the recommendations changed between lookups.")
                if first.keys() == products:
                    repeats.append((earlier, n))
            else:
                first[product] = (n, items)
            pending = None
        elif kind in ("answered", "stopped") and n == len(events) and pending is None:
            outcome = kind
        else:
            return finding("review", [n], "The call sequence is inconsistent.",
                           "Check the request and return order.")
    if pending:
        return finding("review", [len(events)], "The last lookup has no confirmed return.",
                       f"Get the return for the call requested at event {len(events)}.")
    returns = [number for number, _ in first.values()] + [number for _, number in repeats]
    if not outcome or first.keys() != products:
        return finding("review", returns, "The comparison is incomplete.",
                       "Check both product results and the final agent event.")
    if len(repeats) >= 2:
        matches = " and ".join(f"event {n} matched event {earlier}" for earlier, n in repeats)
        return finding("repeated_lookups", returns,
                       f"Both products already had results. Then {matches}.",
                       "Check why the agent kept requesting recommendations.")
    if outcome == "stopped":
        return finding("review", [len(events)], "The agent stopped without enough evidence of repeats.",
                       "Inspect the handler error.")
    detail = ("The agent answered after one extra lookup returned the same items." if repeats
              else "The agent answered once both products had results.")
    return finding("no_alert", returns + [len(events)], detail)


def timing(observations):
    """Require one long call that accounts for most of a complete serial request."""
    events = observations.get("events", [])
    try:
        elapsed = total(observations)
    except ValueError:
        return finding("review", [], "The handler time is missing or invalid.",
                       "Get the measured handler duration.")
    if tuple(e.get("event") for e in events) != TURNS:
        return finding("review", [], "The timing sequence is incomplete or out of order.",
                       "Get the ordered model and tool events for this request.")
    previous = 0
    calls = []
    for n, event in enumerate(events, 1):
        if "span" not in event:
            return finding("review", [n], "The measured interval is missing.",
                           f"Get the start and end times for event {n}.")
        try:
            start, end = span_bounds(event, previous)
        except ValueError as error:
            return finding("review", [n], "The interval is invalid.", str(error))
        if end > elapsed:
            return finding("review", [n], "The interval ends after the handler returned.",
                           "Reconcile the event clock with the handler duration.")
        calls.append((n, event["span"]["kind"], end - start))
        previous = end

    all_events = range(1, len(events) + 1)
    if elapsed < SLOW_US:
        return finding("no_alert", all_events,
                       f"The handler took {elapsed/1000:.3f} ms, below {SLOW_US/1000:g} ms.")
    other = elapsed - sum(duration for _, _, duration in calls)
    if other >= SLOW_US:
        return finding("review", all_events, f"{other/1000:.3f} ms fell outside the calls.",
                       "Get a breakdown of setup and gaps between calls.")
    long_calls = [call for call in calls if call[2] >= SLOW_US]
    if len(long_calls) != 1 or 2 * long_calls[0][2] <= elapsed:
        return finding("review", all_events, "No single call clearly accounts for the wait.",
                       "Check the distribution across calls and other handler work.")
    number, kind, duration = long_calls[0]
    return finding(f"slow_{kind}", [number],
                   f"The {kind} call took {duration/1000:.3f} ms of {elapsed/1000:.3f} ms.",
                   f"Inspect the {kind} call at event {number}.")


def reports(view="complete"):
    results = []
    for path, digest in RECORDINGS.items():
        record = read_recording(path, digest)
        observations = project(record, view)
        rule = timing if "elapsed_us" in observations else repetition
        results.append({"request": record["request"], "rule": rule.__name__,
                        "observations": observations, "finding": rule(observations)})
    return results


def describe(report):
    result = report["finding"]
    label = result["decision"].replace("_", " ").capitalize()
    if result["decision"] in ("slow_model", "slow_tool"):
        label += " call"
    lines = [f"{report['request']} | {report['rule'].capitalize()} | {label}"]
    if result["cite"]:
        prefix = "Event" if len(result["cite"]) == 1 else "Events"
        lines.append(f"  {prefix} {', '.join(map(str, result['cite']))} | {result['reason']}")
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


if __name__ == "__main__":
    main()
