"""Run python -m scripts.replay from the project root."""

from pathlib import Path
import sys

from . import build


def main():
    output = Path("dist/checkout.html")
    try:
        page = build()
        output.parent.mkdir(exist_ok=True)
        output.write_text(page, encoding="utf-8", newline="\n")
    except (OSError, ValueError) as error:
        sys.exit(f"Review required. Replay was not built. {error}")
    print(f"Open {output.resolve().as_uri()} in a browser.")


if __name__ == "__main__":
    main()
