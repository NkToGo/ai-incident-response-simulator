"""Record the two-product control in the cached Linux AMD64 agent image."""

import json
from pathlib import Path
import subprocess
import sys
import uuid

from scripts.capture.stack import local_context

from . import SUGGESTIONS, replay, unique_fields


IMAGE = ("ghcr.io/open-telemetry/demo:3.2.0-agent@sha256:"
         "b4624c4e4914455e1bd2ca7366469dcc9adfb594705cc888288e41f2fd0496b0")
DRIVER = Path(__file__).with_name("observe.py")


def capture():
    docker = ["docker", "--context", local_context()]
    name = "shop-comparison-" + uuid.uuid4().hex
    command = [
        *docker, "run", "--rm", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--log-driver", "none",
        "--memory", "1g", "--cpus", "2", "--pids-limit", "128",
        "--tmpfs", "/tmp:rw,noexec,size=32m", "--user", "65534:65534", "--env", "HOME=/tmp",
        "--entrypoint", "python", IMAGE, "-c", DRIVER.read_text(encoding="utf-8"),
    ]
    try:
        process = subprocess.run(command, input=json.dumps(SUGGESTIONS).encode(),
                                 check=True, capture_output=True, timeout=60)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run([*docker, "rm", "-f", name], capture_output=True, timeout=10)
        raise
    record = json.loads(process.stdout, object_pairs_hook=unique_fields)
    replay(record)
    return record


if __name__ == "__main__":
    try:
        print(json.dumps(capture(), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Review required. Check the local Docker engine, pinned image and agent response.")
