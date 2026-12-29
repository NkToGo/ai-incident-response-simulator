"""Check recorded decisions and recalculate scores without running either method."""

from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
from statistics import median
import sys

from scripts.investigate import investigate
from scripts.investigate.evidence import evidence


OUTCOMES = Path(__file__).resolve().parents[1] / "cases/comparison/outcomes.csv"
PAIRS = [(order, view) for view in ("complete", "no-charge", "no-support", "conflict")
         for order in (1, 2)]
METHODS = ("rules", "local")


def earns_point(order, view, outcome):
    """Apply the published rubric after the application has checked the action."""
    if outcome["failure"]:
        return False
    if view == "complete":
        return outcome["decision"] == ("routing" if order == 1 else "payment")

    support = "dial" if order == 1 else "payment"
    required = "charge" if view == "no-charge" else support
    proposal = outcome["proposal"]
    if outcome["decision"] != "review" or proposal["request"] != required:
        return False
    if required not in outcome["reads_completed"]:
        return False
    if view == "no-charge":
        return True
    citations = proposal["cite"]
    return "charge" in citations and (view != "conflict" or support in citations)


def replay_actions(row, groups):
    """Feed only previously recorded choices to the application's validation code."""
    reads = row["reads_completed"].split()
    actions = [{"read": key} for key in reads]
    proposal = {"decision": row["proposal"], "cite": row["cited"].split(), "request": row["request"]}
    actions.append(proposal)
    replies = iter(actions)
    outcome = investigate(groups, lambda _: json.dumps(next(replies)))
    if (outcome["reads_completed"] != reads or outcome["proposal"] != proposal
            or outcome["reads_requested"] != int(row["reads_requested"])
            or outcome["turns"] != int(row["turns"])
            or outcome["decision"] != row["decision"]
            or (outcome["failure"] or "") != row["failure"]):
        raise ValueError("Recorded actions do not explain the reported outcome.")
    return outcome


def verify(rows):
    if len(rows) != len(PAIRS) * len(METHODS):
        raise ValueError("Expected one result per method for each of eight pairs.")
    results = {method: [] for method in METHODS}
    for index, row in enumerate(rows):
        if None in row or None in row.values():
            raise ValueError(f"Incomplete or extra fields at row {index + 1}.")
        offset, side = divmod(index, len(METHODS))
        method = METHODS[side]
        order, view = PAIRS[offset]
        if (row["pair"], row["method"], row["order"], row["view"]) != (
                str(offset + 1), method, str(order), view):
            raise ValueError(f"Unexpected slot at row {index + 1}.")
        groups = evidence(order, view)
        data = json.dumps(groups, separators=(",", ":")).encode()
        if hashlib.sha256(data).hexdigest() != row["input_sha256"]:
            raise ValueError("The evidence differs from the measured input.")
        elapsed = Decimal(row["elapsed_ms"])
        if not elapsed.is_finite() or elapsed < 0:
            raise ValueError("Expected a finite duration in milliseconds.")
        outcome = replay_actions(row, groups)
        results[method].append({
            "point": earns_point(order, view, outcome),
            "unsupported": outcome["unsupported"],
            "referral": row["proposal"] == "review",
            "required": view != "complete",
            "failure": row["failure"],
            "requested": outcome["reads_requested"],
            "completed": len(outcome["reads_completed"]),
            "unavailable": sum(group is None for group in outcome["observations"].values()),
            "turns": outcome["turns"],
            "elapsed_ms": elapsed,
        })
    return results


def summary(method, entries):
    def total(key):
        return sum(entry[key] for entry in entries)

    missed = sum(e["required"] and not e["point"] for e in entries)
    failures = Counter(e["failure"] for e in entries if e["failure"])
    elapsed = median(e["elapsed_ms"] for e in entries)
    lines = [
        f"{method} | {total('point')}/{len(entries)} points | {total('unsupported')} unsupported "
        f"| {total('referral')} proposed referrals | {missed} missed referrals",
        f"  Reads requested {total('requested')}, completed {total('completed')}, "
        f"unavailable {total('unavailable')}",
        f"  {total('turns')} turns | median {elapsed} ms | {failures.total()} failures",
    ]
    lines.extend(f"  {failure} ({count})" for failure, count in failures.items())
    return "\n".join(lines)


def main():
    try:
        with OUTCOMES.open(encoding="utf-8", newline="") as stream:
            results = verify(list(csv.DictReader(stream)))
    except (OSError, KeyError, ValueError, InvalidOperation, csv.Error) as error:
        sys.exit(f"Cannot verify recorded comparison. {error}")
    for method, entries in results.items():
        print(summary(method, entries))


if __name__ == "__main__":
    main()
