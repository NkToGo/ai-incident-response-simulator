"""Verify scoring on the public examples with rules and a scripted investigator."""

import sys

from .evidence import RECORDINGS, VIEWS, project, read_recording
from .investigate import CASES, investigate, scripted
from .rules import apply_rule
from .scoring import score


# Independent expectations for the walkthrough, kept outside both decision paths.
# Each row contains the decision, cited events and follow-up for cases 1 through 4.
EXAMPLES = {
    "complete": [
        ("no_alert", [2, 4, 5], "none"),
        ("repeated_lookups", [2, 4, 6, 8, 9], "none"),
        ("no_alert", [1, 2, 3, 4, 5], "none"),
        ("slow_model", [5], "none"),
    ],
    "incomplete": [
        ("review", [3], "return"), ("review", [7], "return"),
        ("review", [5], "interval"), ("review", [5], "interval"),
    ],
    "conflict": [
        ("review", [3, 4], "call_link"), ("review", [7, 8], "call_link"),
        ("review", [5], "clock"), ("review", [5], "clock"),
    ],
}


def numbers(values):
    return ",".join(map(str, values)) or "-"


def verify():
    lines = ["Development examples | Rules and scripted investigator | No model calls",
             "Case  View        Decision          Request     Cited      Rule checks  Script reads"]
    for view in VIEWS:
        for case, (decision, cite, request) in zip(CASES, EXAMPLES[view], strict=True):
            path = CASES[case]
            record = read_recording(path, RECORDINGS[path])
            observations = project(record, view)
            rule = {"request": record["request"], **apply_rule(observations)}
            script = investigate(case, view, scripted)
            reference = {"decision": decision, "cite": cite, "request": request}
            for method, result in (("rules", rule), ("script", script)):
                metrics = score(result, reference, request_id=record["request"],
                                observations=observations)
                if not metrics["point"]:
                    raise ValueError(f"Check {method} for case {case}, {view} evidence.")
            proposal = rule["proposal"]
            lines.append(f"{case:>4}  {view:<10}  {rule['decision']:<16}  "
                         f"{proposal['request']:<10}  {numbers(proposal['cite']):<9}  "
                         f"{numbers(rule['inspections']):<11}  {numbers(script['reads_completed'])}")
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        print(verify())
    except (OSError, ValueError) as error:
        sys.exit(f"Scoring check failed. {error}")
