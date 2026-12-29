"""Inspect the shop agent's two-product comparison without Docker or a model."""

import argparse
import json
from pathlib import Path
import sys

from . import EXAMPLE, SECOND, replay, unique_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("recording", nargs="?", type=Path, default=EXAMPLE)
    source.add_argument("--both", action="store_true", help="Compare the two recorded requests")
    parser.add_argument("--through", type=int, help="Stop after this many events in each request")
    args = parser.parse_args()
    paths = (EXAMPLE, SECOND) if args.both else (args.recording,)
    try:
        views = []
        for path in paths:
            record = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
            views.append(replay(record, args.through))
        print("\n\n".join(views))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
