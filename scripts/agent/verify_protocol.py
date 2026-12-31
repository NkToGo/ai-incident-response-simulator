"""Check the frozen shop agent comparison without executing either method."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from scripts.investigate.local import IMAGE, WEIGHTS
from scripts.verify_baseline import identifier, require

from . import unique_fields
from .evidence import RECORDINGS, VIEWS, project, read_recording, split_details
from .proposals import structured


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "cases/agent/protocol.json"
MANIFEST_SHA256 = "bb1970a949cf06ddad22a85b0c095979b8841cad3585fa66c8e809ce0add1df1"
PAIRS = range(1, 11)


def check_file(path, expected):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(data).hexdigest() == expected, "File differs from the frozen version.")
    return data


def verify_public():
    """The pinned manifest binds both the order of pairs and the implementation."""
    data = check_file(MANIFEST, MANIFEST_SHA256)
    manifest = json.loads(data, object_pairs_hook=unique_fields)
    for name, digest in manifest["files"].items():
        check_file(ROOT / name, digest)
    runtime = manifest["runtime"]
    require(runtime["image"] == IMAGE and runtime["weights_sha256"] == WEIGHTS,
            "The local adapter has different runtime pins.")
    require(manifest["methods"] == ["rules", "local"], "Unexpected comparison methods.")
    rows = manifest["pairs"]
    require([row["pair"] for row in rows] == list(PAIRS), "Unexpected pair order.")
    pins = [row[key] for row in rows for key in ("input_sha256", "reference_sha256")]
    require(len(set(pins)) == len(pins) and all(re.fullmatch("[0-9a-f]{64}", pin) for pin in pins),
            "Expected distinct SHA-256 digests.")
    return manifest


def identity(observations):
    """Match projections even when identifiers or JSON field order differ."""
    return json.dumps(observations, sort_keys=True, separators=(",", ":"), allow_nan=False)


def development_inputs():
    known = set()
    for path, digest in RECORDINGS.items():
        record = read_recording(path, digest)
        for view in VIEWS:
            known.add(identity(project(record, view)))
    return known


def read_part(directory, pair, expected, fields):
    data = check_file(directory / f"{pair:02}.json", expected)
    part = json.loads(data, object_pairs_hook=unique_fields)
    require(part.keys() == {"pair", "nonce", *fields} and part["pair"] == pair,
            "Unexpected pair or file layout.")
    require(re.fullmatch("[0-9a-f]{32}", part["nonce"]), "Invalid nonce.")
    return part


def read_pair(directory, row):
    """Keep the request handle, file metadata and reference out of the evidence."""
    pair = row["pair"]
    source = read_part(directory / "inputs", pair, row["input_sha256"], {"request", "observations"})
    key = read_part(directory / "references", pair, row["reference_sha256"], {"reference"})
    require(source["nonce"] != key["nonce"], "Expected independent nonces.")
    observations = source["observations"]
    timed = pair > 5
    require(observations.keys() == {"events", "elapsed_us" if timed else "products"},
            "Unexpected observation fields.")
    _, checks = split_details(observations)
    valid_count = len(checks) == 5 if timed else 1 <= len(checks) <= 4
    require(valid_count, "Unexpected read budget.")
    reference = key["reference"]
    require(structured(reference) and reference["cite"]
            and max(reference["cite"]) <= len(observations["events"])
            and len(set(reference["cite"])) == len(reference["cite"]),
            "Invalid reference structure.")
    return identifier(source, "request"), observations, reference


def verify_bundle(directory, manifest):
    expected = {f"{pair:02}.json" for pair in PAIRS}
    for group in ("inputs", "references"):
        require({file.name for file in (directory / group).iterdir()} == expected,
                "Expected one file of each kind per pair.")
    seen = development_inputs()
    requests = set()
    for row in manifest["pairs"]:
        request, observations, _ = read_pair(directory, row)
        projected = identity(observations)
        require(request not in requests and projected not in seen, "Duplicate request or evidence.")
        requests.add(request)
        seen.add(projected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Also check the reserved inputs and references")
    args = parser.parse_args()
    try:
        manifest = verify_public()
        if args.bundle is not None:
            verify_bundle(args.bundle, manifest)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        sys.exit("Verification failed. Check the frozen files and pair order.")
    print("Frozen protocol | 10 pairs | Rules then local investigator | 20 attempts | No retries")
    print(f"Method revision {manifest['method_revision']}")
    if args.bundle is None:
        print("Public manifest and source files verified. Reserved files were not checked.")
    else:
        print("Verified 10 distinct inputs and 10 separate references against the manifest.")
    print("No investigations or model calls.")


if __name__ == "__main__":
    main()
