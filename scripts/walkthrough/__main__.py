"""Run python -m scripts.walkthrough from the project root."""

import csv
from pathlib import Path
import sys

from . import build


def main():
    output = Path("dist/walkthrough/index.html")
    try:
        page = build()
        output.parent.mkdir(exist_ok=True, parents=True)
        output.write_text(page, encoding="utf-8", newline="\n")
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as error:
        sys.exit(f"Review required. Walkthrough was not built. {error}")
    print(f"Open {output.resolve().as_uri()} in a browser.")


if __name__ == "__main__":
    main()
