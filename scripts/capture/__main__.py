"""Place one synthetic order in a fresh local shop and print a scrubbed recording."""

import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import time

from scripts.capture.observe import reduce_order
from scripts.capture.stack import HERE, shop


def batches(archive):
    """Read complete OTLP lines from the collector's memory volume, without extracting files."""
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            if member.isfile() and Path(member.name).name in ("traces", "logs", "metrics"):
                for line in tar.extractfile(member):
                    if line.endswith(b"\n"):
                        yield json.loads(line)


def capture(run):
    client = (HERE / "request.js").read_bytes()
    receipt = json.loads(run("run", "--rm", "--no-deps", "-T", "--entrypoint",
                             "/nodejs/bin/node", "payment", "-", data=client))
    # Exporters flush asynchronously. Only poll the collector, never retry PlaceOrder.
    deadline = time.monotonic() + 30
    while True:
        time.sleep(2)
        archive = run("cp", "otel-collector:/signals/.", "-")
        try:
            return reduce_order(receipt, list(batches(archive)))
        except ValueError:
            if time.monotonic() >= deadline:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local OpenTelemetry demo 3.2.0 directory")
    args = parser.parse_args()
    try:
        with shop(args.source) as run:
            evidence = capture(run)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(f"Capture failed. {error}")
    except (KeyError, TypeError, AttributeError):
        sys.exit("Capture failed. Unexpected response or telemetry format.")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
