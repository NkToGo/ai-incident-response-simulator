"""Run a paired rehearsal on the published shop requests, without a model."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from .evidence import split_details
from .investigate import investigate_snapshot, load_request, scripted
from .report import describe, summarize
from .rules import check_snapshot
from .scoring import ALERTS, score
from .verify_scoring import examples


METHODS = ("rules", "scripted")


def digest(value):
    data = json.dumps(value, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def conditions():
    """Identify the offline implementation without requiring a Git checkout."""
    folder = Path(__file__).resolve().parent
    sources = ("__init__", "compare", "evidence", "investigate", "proposals", "report",
               "rules", "scoring", "timing", "verify_scoring", "../verify_baseline")
    code = [(folder / f"{name}.py").read_text(encoding="utf-8") for name in sources]
    return {"code_sha256": digest(code), "python": sys.version.split()[0], "platform": sys.platform}


def plan():
    """Declare every slot before the first attempt. Only the scorer gets the references."""
    slots, references = [], []
    inputs = set()
    for pair, (case, view, reference) in enumerate(examples(), 1):
        request, observations = load_request(case, view)
        # Ignore field order for duplicate detection. Pin the exact order for dispatch.
        identity = json.dumps(observations, sort_keys=True)
        if identity in inputs:
            raise ValueError("Duplicate projected request.")
        inputs.add(identity)
        input_digest = digest(observations)
        reference_digest = digest(reference)
        references.append(reference)
        for method in METHODS:
            slots.append({"pair": pair, "case": case, "view": view, "method": method,
                          "request": request, "input_sha256": input_digest,
                          "reference_sha256": reference_digest, "state": "unstarted",
                          "elapsed_ms": None, "point": 0, "failure": None})
    return slots, references


def attempt(slot, observations, reference):
    seen, checks = split_details(observations)
    request = slot["request"]
    started = time.perf_counter_ns()
    if slot["method"] == "rules":
        result = {"request": request, **check_snapshot(seen, checks)}
        counts = ("inspections",)
    elif slot["method"] == "scripted":
        result = investigate_snapshot(request, seen, checks, scripted, record_interrupt=True)
        counts = ("reads_requested", "reads_completed", "turns")
    else:
        raise ValueError("Unknown rehearsal method.")
    elapsed = (time.perf_counter_ns() - started) / 1_000_000
    metrics = score(result, reference, request_id=request, observations=observations)
    state = "failed" if metrics["failure"] else "completed"
    if metrics["failure"] == "interrupted":
        state = "interrupted"
    # Retain typed actions and counts only. No raw replies, evidence or exception messages.
    return {"state": state, "elapsed_ms": elapsed, **metrics,
            **{key: result[key] for key in ("proposal", "decision", *counts)}}


def save(path, report):
    """Replace the last snapshot only after the new one has reached disk."""
    snapshot = {**report, "summary": summarize(report["slots"])}
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write((json.dumps(snapshot, indent=2, allow_nan=False) + "\n").encode())
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def run(output=None):
    stamp = conditions()
    slots, references = plan()
    report = {"mode": "development", "conditions": stamp, "slots": slots,
              "complete": False, "stop": None}
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.touch(exist_ok=False)
        save(output, report)
    for slot in slots:
        try:
            if conditions() != stamp:
                report["stop"] = "conditions changed"
                break
            reference = references[slot["pair"] - 1]
            request, observations = load_request(slot["case"], slot["view"])
            if (request != slot["request"] or digest(observations) != slot["input_sha256"]
                    or digest(reference) != slot["reference_sha256"]):
                report["stop"] = "input or reference changed"
                break
        except (OSError, ValueError):
            report["stop"] = "input or conditions unavailable"
            break
        except KeyboardInterrupt:
            report["stop"] = "interrupted"
            break

        # A hard stop after dispatch must never leave the slot available for another try.
        slot.update(state="interrupted", failure="interrupted",
                    missed_fault=reference["decision"] in ALERTS,
                    missed_referral=reference["decision"] == "review")
        if output is not None:
            save(output, report)
        try:
            slot.update(attempt(slot, observations, reference))
        except KeyboardInterrupt:
            pass  # Keep the interruption marker if no structured outcome was returned.
        except (OSError, RuntimeError, ValueError):
            slot.update(state="failed", failure="verification failed")
            report["stop"] = "verification failed"
            break
        if slot["state"] == "interrupted":
            report["stop"] = "interrupted"
            break
        if output is not None and slot is not slots[-1]:
            save(output, report)
    else:
        report["complete"] = True
    if output is not None:
        save(output, report)
    report["summary"] = summarize(slots)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save progress to a new JSON file")
    args = parser.parse_args()
    try:
        report = run(args.output)
    except KeyboardInterrupt:
        sys.exit("Rehearsal interrupted. Check the last snapshot if saving to a file.")
    except FileExistsError:
        sys.exit("Output already exists. Choose a new file for a separate rehearsal.")
    except (OSError, ValueError):
        sys.exit("Check the original shop recordings and the report destination.")
    print(describe(report))
    if not report["complete"] or not all(slot["point"] for slot in report["slots"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
