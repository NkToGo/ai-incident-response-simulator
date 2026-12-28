"""Inspect one recorded failed checkout using rules or a local model."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import investigate, rules
from .evidence import evidence, RECORDINGS, VIEWS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", type=int, choices=RECORDINGS, default=1)
    parser.add_argument("--view", choices=VIEWS, default="complete")
    parser.add_argument("--model", type=Path, help="Pinned local GGUF file (default: use rules)")
    args = parser.parse_args()
    try:
        groups = evidence(args.order, args.view)
        choose = rules
        if args.model:
            from .local import prepare
            choose = prepare(args.model)
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Review required. Check the recording, model file and local Docker setup.")
    result = investigate(groups, choose)
    print(json.dumps(result, indent=2))
    if result["failure"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
