"""Check the recorded shop agent comparison without running either method."""

import argparse
import json
from math import isfinite
from pathlib import Path
import sys

from scripts.verify_baseline import require

from . import unique_fields
from .evidence import open_detail, split_details
from .proposals import adjudicate, structured
from .report import summarize
from .scoring import score
from .verify_protocol import (MANIFEST, MANIFEST_SHA256, check_file, read_pair,
                              verify_bundle, verify_public)


RESULTS = MANIFEST.with_name("results.json")
RESULTS_SHA256 = "7c34fabe116fd560f8f73911717db948438b4a63a5225f607c7178c41213434f"


def check_attempt(row, limits):
    """Check record accounting and release decisions before adding up points."""
    elapsed = row["elapsed_ms"]
    require(type(elapsed) in (float, int) and isfinite(elapsed) and elapsed >= 0,
            "Expected a measured duration in milliseconds.")
    local = row["method"] == "local"
    failure = row["failure"]
    opened = row["reads_completed" if local else "inspections"]
    lookup = row["pair"] <= 5
    maximum = limits["lookup_reads" if lookup else "timing_reads"]
    allowed = range(2, 2 * maximum + 1, 2) if lookup else range(1, maximum + 1)
    unavailable = row["unavailable"]
    require(all(type(n) is int and n in allowed for n in opened)
            and len(set(opened)) == len(opened) == row["records_examined"]
            and len(set(unavailable)) == len(unavailable) and set(unavailable) <= set(opened),
            "Invalid recorded reads.")
    if local:
        require("inspections" not in row and row["turns"] == len(opened) + 1
                and row["reads_requested"] == len(opened) + (failure == "denied read"),
                "Inconsistent investigator counts.")
    else:
        require(not {"turns", "reads_requested", "reads_completed"}.intersection(row)
                and opened == list(allowed)[:len(opened)], "Invalid direct inspections.")

    proposal = row["proposal"]
    require(type(row["point"]) is int and row["point"] in (0, 1)
            and row["unsupported"] == (failure == "unsupported diagnosis"),
            "Invalid score or support flag.")
    if failure is None:
        require(row["state"] == "completed" and structured(proposal)
                and row["decision"] == proposal["decision"], "Invalid released proposal.")
    else:
        require(row["state"] == "failed" and row["point"] == 0 and row["decision"] == "review",
                "A failed attempt must stay open and earn zero.")
        if failure in ("unsupported diagnosis", "invalid referral"):
            require(structured(proposal) and (proposal["decision"] == "review")
                    == (failure == "invalid referral"), "Invalid blocked proposal.")
        else:
            require(local and proposal is None and failure in
                    ("invalid action", "denied read", "timeout", "local runtime"),
                    "Unexpected investigation failure.")


def rescore(row, source):
    """Rebuild only what the method opened and check its saved proposal."""
    request, observations, reference = source
    seen, checks = split_details(observations)
    opened = row["inspections"] if row["method"] == "rules" else row["reads_completed"]
    for n in opened:
        open_detail(seen, checks, n)
    if row["proposal"] is not None:
        checked = adjudicate(row["proposal"], seen)
        require(all(row[k] == v for k, v in checked.items()), "Inconsistent release decision.")
    result = {**row, "request": request, "observations": seen}
    metrics = score(result, reference, request_id=request, observations=observations)
    require(all(row[k] == v for k, v in metrics.items()), "Recorded score differs.")


def verify(record, manifest, bundle=None):
    require(record["manifest_sha256"] == MANIFEST_SHA256
            and record["protocol_revision"] == "1ec1c14a6053553bbe62d0bf4f96bccc4912316b",
            "Different protocol.")
    if bundle is not None:
        verify_bundle(bundle, manifest)
    slots = record["slots"]
    order = [(pair, method) for pair in manifest["pairs"] for method in manifest["methods"]]
    for row, (pair, method) in zip(slots, order, strict=True):
        require(row["method"] == method and all(row[k] == v for k, v in pair.items()),
                "Unexpected method, pair or evidence digest.")
        check_attempt(row, manifest["limits"])
        if bundle is not None:
            rescore(row, read_pair(bundle, pair))
    summary = summarize(slots)
    require(summary == record["summary"], "Totals differ from the recorded attempts.")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path,
                        help="Recheck support and scores with reserved files")
    args = parser.parse_args()
    try:
        manifest = verify_public()
        data = check_file(RESULTS, RESULTS_SHA256)
        summary = verify(json.loads(data, object_pairs_hook=unique_fields), manifest, args.bundle)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        sys.exit("Verification failed. Check the recorded results, protocol and evidence files.")
    for method in manifest["methods"]:
        total = summary[method]
        print(f"{method} | {total['point']}/{total['planned']} points | "
              f"{total['records_examined']} records | {total['median_ms']:.4f} ms median")
        print(f"  {total['missed_fault']} missed faults | {total['false_alarm']} false alarms | "
              f"{total['missed_referral']} missed referrals | "
              f"{total['unnecessary_referral']} unnecessary referrals")
        if method == "local":
            print(f"  {total['reads_requested']} reads requested | {total['turns']} model turns")
        for failure, count in total["failures"].items():
            print(f"  {failure} ({count})")
    paired = summary["both_correct"]
    if paired:
        print(f"Both correct on {len(paired)} of {len(manifest['pairs'])} pairs | "
              f"Records on those pairs | rules {summary['rules']['paired_records']} | "
              f"local {summary['local']['paired_records']}")
    else:
        print("No jointly correct pairs. Read comparison unavailable.")
    if args.bundle is None:
        print("Verified recorded outcomes and totals. Reserved evidence was not checked.")
    else:
        print("Rechecked each outcome against the frozen evidence and references.")
    print("No investigations or model calls.")


if __name__ == "__main__":
    main()
