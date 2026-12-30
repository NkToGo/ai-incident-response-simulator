"""Investigate recorded shop agent requests with a script or a local model."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from . import unique_fields
from .evidence import RECORDINGS, VIEWS, project, read_recording
from .proposals import structured, supported
from .rules import SLOW_US


CASES = dict(enumerate(RECORDINGS, 1))


def open_request(case, view):
    """Validate all source links, then set aside the optional fields of this copy."""
    path = CASES[case]
    record = read_recording(path, RECORDINGS[path])
    seen = project(record, view)
    checks = {}
    for n, row in enumerate(seen["events"], 1):
        if "elapsed_us" in seen:
            checks[n] = {"span": row.pop("span", None)}
        elif row["event"] == "completed":
            checks[n] = {key: row.pop(key) for key in ("call", "tool", "items")}
    return record["request"], seen, checks


def investigate(case, view, choose):
    """Give the responder one JSON snapshot per turn. Only new reads can add turns."""
    request, seen, checks = open_request(case, view)
    started = time.perf_counter_ns()
    result = {"request": request, "observations": seen, "reads_requested": 0,
              "reads_completed": [], "turns": 0, "proposal": None,
              "decision": "review", "unsupported": False}

    def finish(failure=None):
        result["failure"] = failure
        result["elapsed_ms"] = (time.perf_counter_ns() - started) / 1_000_000
        return result

    while True:
        result["turns"] += 1
        try:
            reply = choose(json.dumps(seen, separators=(",", ":")))
            if not isinstance(reply, str) or len(reply) > 512:
                return finish("invalid action")
            action = json.loads(reply, object_pairs_hook=unique_fields)
        except (TimeoutError, subprocess.TimeoutExpired):
            return finish("timeout")
        except (OSError, subprocess.SubprocessError, RuntimeError, StopIteration):
            return finish("local runtime")
        except ValueError:
            return finish("invalid action")
        if not isinstance(action, dict):
            return finish("invalid action")
        if "read" in action:
            result["reads_requested"] += 1
            n = action["read"]
            if action.keys() != {"read"} or type(n) is not int or n not in checks:
                return finish("denied read")
            seen["events"][n - 1].update(checks.pop(n))
            result["reads_completed"].append(n)
            continue

        if not structured(action):
            return finish("invalid action")
        result["proposal"] = action
        if not supported(action, seen):
            if action["decision"] == "review":
                return finish("invalid referral")
            result["unsupported"] = True
            return finish("unsupported diagnosis")
        result["decision"] = action["decision"]
        return finish()


def scripted(text):
    """Illustrate a last-event-first investigation using only the supplied snapshot."""
    seen = json.loads(text)
    events = seen["events"]
    last = len(events)

    def propose(decision, cite, request="none"):
        return json.dumps({"decision": decision, "cite": cite, "request": request})

    if "products" in seen:
        if events[-1]["event"] == "requested":
            return propose("review", [last], "return")
        results = []
        for n in range(last - 1, 0, -2):
            row = events[n - 1]
            if "items" not in row:
                return json.dumps({"read": n})
            if row["call"] != n - 1:
                return propose("review", [n - 1, n], "call_link")
            results.append((events[n - 2]["product"], tuple(row["items"])))
        duplicates = len(results) - len(set(results))
        decision = "repeated_lookups" if duplicates >= 2 else "no_alert"
        return propose(decision, [*range(2, last, 2), last])

    for n in range(last, 0, -1):
        row = events[n - 1]
        if "span" not in row:
            return json.dumps({"read": n})
        span = row["span"]
        if span is None:
            return propose("review", [n], "interval")
        if span["end_us"] > seen["elapsed_us"]:
            return propose("review", [n], "clock")
    for n, row in enumerate(events, 1):
        span = row["span"]
        if span["end_us"] - span["start_us"] >= SLOW_US:
            return propose("slow_" + span["kind"], [n])
    return propose("no_alert", list(range(1, last + 1)))


def describe(result):
    proposal = result["proposal"]
    label = result["decision"].replace("_", " ").capitalize()
    reads = ", ".join(map(str, result["reads_completed"])) or "none"
    lines = [f"{result['request']} | {label} | Read order {reads}"]
    if result["failure"]:
        claim = proposal["decision"] if proposal else "No valid action"
        lines.append(f"  Blocked | {claim} | {result['failure']}")
        if proposal:
            events = result["observations"]["events"]
            cited = [f"{n} ({events[n - 1]['event']})" if n <= len(events) else f"{n} (out of range)"
                     for n in proposal["cite"]]
            lines.append(f"  Proposed citations {', '.join(cited) or 'none'} "
                         f"| Requested {proposal['request']}")
    else:
        cites = proposal["cite"]
        n = max(cites)
        seen = result["observations"]
        label = "event" if len(cites) == 1 else "events"
        lines.append(f"  Cited {label} {', '.join(map(str, cites))}")
        if proposal["decision"] == "review":
            lines.append("  " + {
                "return": f"Get the return for the lookup requested at event {n}.",
                "call_link": f"Check which call produced the return at event {n}.",
                "interval": f"Get the start and end times for event {n}.",
                "clock": f"Reconcile event {n} with the handler clock.",
            }[proposal["request"]])
        elif proposal["decision"].startswith("slow_"):
            span = seen["events"][n - 1]["span"]
            duration = (span["end_us"] - span["start_us"]) / 1000
            lines.append(f"  Event {n} took {duration:.3f} ms of {seen['elapsed_us']/1000:.3f} ms.")
        elif "elapsed_us" in seen:
            lines.append(f"  Handler time was {seen['elapsed_us']/1000:.3f} ms.")
        else:
            events = seen["events"]
            first = {}
            for number in range(2, len(events), 2):
                product = events[number - 2]["product"]
                earlier = first.setdefault(product, number)
                if earlier != number:
                    lines.append(f"  Event {number} returned the same items as event {earlier}.")
            lines.append(f"  {len(cites) - 1} lookups returned. "
                         f"The shop agent {events[-1]['event']}.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=int, choices=CASES,
                        help="Select one request (all by default with the script)")
    parser.add_argument("--view", choices=VIEWS, default="complete")
    parser.add_argument("--model", type=Path, help="Use the pinned local GGUF for one --case")
    parser.add_argument("--json", action="store_true", help="Include opened evidence and proposals")
    args = parser.parse_args()
    choose = scripted
    method = "scripted"
    if args.model:
        if args.case is None:
            parser.error("Select one --case for local inference.")
        from .local import prepare
        try:
            choose = prepare(args.model)
        except (OSError, ValueError, subprocess.SubprocessError):
            sys.exit("Review required. Check the pinned model, cached image and local Docker engine.")
        method = "local"

    cases = [args.case] if args.case else CASES
    try:
        results = [investigate(case, args.view, choose) for case in cases]
    except (OSError, ValueError):
        sys.exit("Review required. Check the original shop recordings.")
    if args.json:
        report = {"investigator": method, "view": args.view, "results": results}
        print(json.dumps(report, indent=2))
    else:
        label = "Local model" if method == "local" else "Scripted"
        print(f"Recorded shop agent | {label} investigator | {args.view} evidence\n")
        print("\n\n".join(map(describe, results)))
    if any(row["failure"] for row in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
