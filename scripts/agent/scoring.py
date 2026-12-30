"""Score one completed or failed attempt against a separately supplied reference."""

from .evidence import open_detail, split_details
from .proposals import adjudicate, structured


ALERTS = ("repeated_lookups", "slow_model", "slow_tool")


def replay_reads(result, request_id, observations):
    """Rebuild the visible evidence from the validated projection and the recorded reads."""
    if result["request"] != request_id:
        raise ValueError("The attempt belongs to a different request.")
    if ("inspections" in result) == ("reads_completed" in result):
        raise ValueError("Expected either direct inspections or investigator reads.")
    if "inspections" in result:
        opened = result["inspections"]
    else:
        opened = result["reads_completed"]
        denied = int(result["failure"] == "denied read")
        if result["reads_requested"] != len(opened) + denied or result["turns"] != len(opened) + 1:
            raise ValueError("The investigator counts disagree with the recorded reads.")

    seen, checks = split_details(observations)
    unavailable = []
    for n in opened:
        row = open_detail(seen, checks, n)
        if "span" in row and row["span"] is None:
            unavailable.append(n)
    if seen != result["observations"]:
        raise ValueError("The recorded reads do not explain the visible evidence.")
    return seen, opened, unavailable


def score(result, reference, *, request_id, observations):
    """Check support before matching the decision, citation set and requested evidence."""
    if (not structured(reference) or not reference["cite"]
            or len(set(reference["cite"])) != len(reference["cite"])):
        raise ValueError("Expected a reference with distinct event citations.")
    seen, opened, unavailable = replay_reads(result, request_id, observations)
    checked = adjudicate(result["proposal"], seen)
    proposal = checked["proposal"]
    proposed = proposal["decision"] if proposal else None
    expected = reference["decision"]
    point = (result["failure"] is None and not result["unsupported"]
             and checked["failure"] is None and proposed == result["decision"] == expected
             and proposal["request"] == reference["request"]
             and set(proposal["cite"]) == set(reference["cite"]))
    return {
        "point": int(point),
        "false_alarm": expected == "no_alert" and proposed in ALERTS,
        "missed_fault": expected in ALERTS and not point,
        "missed_referral": expected == "review" and not point,
        "unnecessary_referral": expected != "review" and proposed == "review",
        "unsupported": result["unsupported"] or checked["unsupported"],
        "failure": result["failure"] or checked["failure"],
        "records_examined": len(opened),
        "unavailable": unavailable,
    }
