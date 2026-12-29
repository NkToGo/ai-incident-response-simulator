"""Inspect the shop agent's two-product comparison without Docker or a model."""

import argparse
import json
from pathlib import Path
import sys

from . import EXAMPLE, replay, unique_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", nargs="?", type=Path, default=EXAMPLE)
    parser.add_argument("--through", type=int, help="Stop after this many events")
    args = parser.parse_args()
    try:
        record = json.loads(args.recording.read_bytes(), object_pairs_hook=unique_fields)
        print(replay(record, args.through))
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. {error}")


if __name__ == "__main__":
    main()
