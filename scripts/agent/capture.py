"""Record a two-product request in the cached Linux AMD64 agent image."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid

from scripts.capture.stack import local_context

from . import CAPTURE_SECONDS, MAX_CALLS, SUGGESTIONS, replay, unique_fields
from .timing import intervals


IMAGE = ("ghcr.io/open-telemetry/demo:3.2.0-agent@sha256:"
         "b4624c4e4914455e1bd2ca7366469dcc9adfb594705cc888288e41f2fd0496b0")
DRIVER = Path(__file__).with_name("observe.py")


def capture(repeat=False, *, timing=None):
    if timing not in (None, "ordinary", "delayed") or (repeat and timing):
        raise ValueError("Choose one capture mode.")
    docker = ["docker", "--context", local_context()]
    name = "shop-comparison-" + uuid.uuid4().hex
    command = [
        *docker, "run", "--rm", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--log-driver", "none",
        "--memory", "1g", "--cpus", "2", "--pids-limit", "128",
        "--tmpfs", "/tmp:rw,noexec,size=32m", "--user", "65534:65534", "--env", "HOME=/tmp",
        # Each lookup takes a model step and a tool step in every capture mode.
        "--env", f"GRAPH_RECURSION_LIMIT={2 * MAX_CALLS}",
        "--entrypoint", "python", IMAGE, "-c", DRIVER.read_text(encoding="utf-8"),
    ]
    if repeat:
        command.append("--repeat")
    if timing:
        command.extend(["--timing", timing])
    try:
        process = subprocess.run(command, input=json.dumps(SUGGESTIONS).encode(),
                                 check=True, capture_output=True, timeout=CAPTURE_SECONDS)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run([*docker, "rm", "-f", name], capture_output=True, timeout=10)
        raise
    record = json.loads(process.stdout, object_pairs_hook=unique_fields)
    if timing:
        intervals(record)
        return record
    replay(record)
    events = record["events"]
    products = [e["product"] for e in events if e["event"] == "requested"]
    expected = list(SUGGESTIONS) * (2 if repeat else 1)
    if products != expected or events[-1]["event"] != ("stopped" if repeat else "answered"):
        raise ValueError("Unexpected sequence from the scripted agent.")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--repeat", action="store_true", help="Keep alternating between the products")
    mode.add_argument("--timing", choices=("ordinary", "delayed"),
                      help="Measure the handler, model and tools for one successful comparison")
    args = parser.parse_args()
    try:
        print(json.dumps(capture(args.repeat, timing=args.timing), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Review required. Check the local Docker engine, pinned image and agent response.")
