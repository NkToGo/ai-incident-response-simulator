"""Build three guided incidents from the recorded order, proposal and shop requests."""

import csv
import hashlib
import json
from pathlib import Path

from scripts import replay, verify_comparison
from scripts.agent.evidence import read_recording
from scripts.investigate.evidence import RECORDINGS, project


HERE = Path(__file__).parent


def recorded_proposal(order):
    """Check the recorded actions against the same evidence used for this walkthrough."""
    groups = project(order)
    with verify_comparison.OUTCOMES.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream)
                if row["pair"] == "1" and row["method"] == "local"]
    if len(rows) != 1:
        raise ValueError("Expected one recorded local proposal for the first pair.")
    row = rows[0]
    if None in row or None in row.values():
        raise ValueError("Incomplete or extra fields in the recorded proposal.")
    digest = hashlib.sha256(json.dumps(groups, separators=(",", ":")).encode()).hexdigest()
    if (row["order"], row["view"], row["input_sha256"]) != ("1", "complete", digest):
        raise ValueError("The proposal and order must use the same evidence.")
    outcome = verify_comparison.replay_actions(row, groups)
    # The explanation on the decision screen describes this specific rejected proposal.
    if (outcome["proposal"] != {"decision": "routing", "cite": ["checkout", "dial"], "request": "dial"}
            or outcome["decision"] != "review" or not outcome["unsupported"]
            or outcome["reads_completed"] != ["charge", "dial", "payment"]):
        raise ValueError("Review the recorded diagnosis and its citations.")
    return outcome["proposal"]


def practice_evidence():
    """Keep only the checked events and intervals, without the console's assessments."""
    data = replay.agent_recordings()
    for request in data["requests"]:
        del request["findings"]
    for request in data["timing"]:
        complete = request.pop("views")["complete"]
        request["views"] = {"complete": {"spans": complete["spans"]}}
    return data


def build():
    order = read_recording(*RECORDINGS[1])
    proposal = recorded_proposal(order)
    view = replay.full_view(order)
    # Package observations separately from the model's proposal. Omit the console findings.
    records = {key: {"data": view["records"][key]["data"]}
               for key in ("order", "dial", "call", "log", "receipt")}
    data = {"view": {"trace": view["trace"], "records": records}, "proposal": proposal}
    page = (HERE / "index.html").read_text(encoding="utf-8")
    page = replay.include_practice(page, HERE / "walkthrough.css")
    page = page.replace("/* agent recordings */", json.dumps(practice_evidence()).replace("<", "\\u003c"))
    scripts = [replay.HERE / "routing.js", replay.HERE / "verification.js",
               replay.HERE / "practice.js", HERE / "walkthrough.js"]
    page = page.replace("/* code */", "\n".join(path.read_text(encoding="utf-8") for path in scripts))
    return page.replace("/* evidence */", json.dumps(data).replace("<", "\\u003c"))
