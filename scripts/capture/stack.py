"""Run only the pinned checkout dependencies in a disposable local project."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

from scripts.verify_source import read_pinned


HERE = Path(__file__).resolve().parent
IMAGES = json.loads((HERE / "images.json").read_text(encoding="utf-8"))
INPUTS = (".env", "compose.yaml", "src/flagd/demo.flagd.json", "src/postgresql/init.sql")


def isolated_config(upstream):
    """Keep the upstream service settings, discarding global names and host access."""
    services = {}
    for name, image in IMAGES.items():
        original = upstream["services"][name]
        tag, _, digest = image.partition("@")
        if tag != original["image"] or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"Image pin mismatch for {name}")
        keys = ("logging", "healthcheck", "depends_on", "command", "environment",
                "read_only", "tmpfs", "user")
        if name == "otel-collector":
            keys = ("logging",)
        service = {key: original[key] for key in keys if key in original}
        service["mem_limit"] = original["deploy"]["resources"]["limits"]["memory"]
        service.update(image=image, platform="linux/amd64")
        services[name] = service

    # The Go servers and their gRPC health probes can stall together at 20 MiB.
    for name in ("checkout", "product-catalog"):
        services[name]["mem_limit"] = "64m"
    # gRPC records the channel's original target before DNS resolution.
    services["checkout"]["environment"] = {
        **services["checkout"]["environment"],
        "GRPC_GO_LOG_SEVERITY_LEVEL": "info",
        "OTEL_METRIC_EXPORT_INTERVAL": "3000",
    }
    services["flagd"]["volumes"] = ["./src/flagd:/etc/flagd:ro"]
    services["astronomy-db"]["volumes"] = [
        "./src/postgresql/init.sql:/docker-entrypoint-initdb.d/init.sql:ro"
    ]
    services["otel-collector"].update(
        command=["--config=/etc/collector.yaml"],
        volumes=["./collector.yaml:/etc/collector.yaml:ro", "signals:/signals"],
    )
    # The Node telemetry hook keeps listening for SIGTERM after the gRPC server
    # closes. Run Node under init and use the service's one-shot SIGINT handler.
    services["payment"].update(init=True, stop_signal="SIGINT")
    services["payment"]["environment"] = {
        **services["payment"]["environment"], "OTEL_METRIC_EXPORT_INTERVAL": "3000",
    }
    signals = {"driver_opts": {"type": "tmpfs", "device": "tmpfs", "o": "size=32m,mode=1777"}}
    return {"networks": {"default": {"internal": True}}, "services": services,
            "volumes": {"signals": signals}}


def local_context():
    if os.environ.get("DOCKER_HOST"):
        raise ValueError("Unset DOCKER_HOST and select a local Docker context.")
    context = subprocess.check_output(["docker", "context", "show"], text=True).strip()
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"],
        text=True,
    ).strip()
    if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
        raise ValueError("Select a local Docker socket or named pipe.")
    return context


def check_shop(docker, project, ids):
    """Verify the running containers before the client can place an order."""
    network = project + "_default"
    internal = subprocess.check_output(
        [*docker, "network", "inspect", network, "--format", "{{.Internal}}"], timeout=15,
    )
    if internal.strip() != b"true" or len(ids) != len(IMAGES):
        raise RuntimeError("The isolated checkout network or required services are unavailable.")
    running = json.loads(subprocess.check_output([*docker, "inspect", *ids], timeout=15))
    if {c["Config"]["Labels"]["com.docker.compose.service"] for c in running} != set(IMAGES):
        raise RuntimeError("Unexpected checkout services.")
    for container in running:
        config = container["Config"]
        service = config["Labels"]["com.docker.compose.service"]
        state = container["State"]
        if (not state["Running"] or state.get("Health", {}).get("Status", "healthy") != "healthy"
                or set(container["NetworkSettings"]["Networks"]) != {network}
                or container["HostConfig"]["PortBindings"]
                or config["Image"].split("@")[-1] != IMAGES[service].split("@")[-1]):
            raise RuntimeError(f"Check the availability, network and image of {service}.")


def check_stopped(docker, ids):
    # Compose can report success even if it had to use SIGKILL after the timeout.
    states = json.loads(subprocess.check_output([*docker, "inspect", *ids], timeout=15))
    for container in states:
        service = container["Config"]["Labels"]["com.docker.compose.service"]
        state = container["State"]
        expected = {"payment": 130, "email": 143}.get(service, 0)
        if state["Status"] != "exited" or state["OOMKilled"] or state["ExitCode"] not in (0, expected):
            raise RuntimeError(f"Unexpected shutdown of {service}.")


@contextmanager
def shop(source, *, routing_failure=False, payment_failure=False):
    if routing_failure and payment_failure:
        raise ValueError("Select only one failure per shop.")
    context = local_context()
    project = "checkout-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory(prefix=project) as temp:
        root = Path(temp)
        for name in INPUTS:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(read_pinned(source, name).encode())
        if routing_failure or payment_failure:
            # Only the disposable copy changes. The observer never reads this file.
            path = root / "src/flagd/demo.flagd.json"
            flags = json.loads(path.read_bytes())
            if routing_failure:
                flags["flags"]["paymentUnreachable"]["defaultVariant"] = "on"
            else:
                flags["flags"]["paymentFailure"]["defaultVariant"] = "100%"
            path.write_text(json.dumps(flags), encoding="utf-8")
        (root / "collector.yaml").write_bytes((HERE / "collector.yaml").read_bytes())

        # Compose lets shell values override the demo's service addresses and settings.
        allowed = ("PATH", "HOME", "USERPROFILE", "SystemRoot", "TEMP", "TMP",
                   "DOCKER_CONFIG", "APPDATA", "LOCALAPPDATA")
        env = {k: os.environ[k] for k in allowed if k in os.environ}
        env["DEMO_VERSION"] = "3.2.0"
        docker = ["docker", "--context", context]
        compose = [*docker, "compose", "--progress", "quiet", "-p", project, "-f"]

        def run(*args, data=None, timeout=60):
            return subprocess.check_output([*compose, "shop.json", *args], input=data,
                                           cwd=root, env=env, timeout=timeout)

        upstream = subprocess.check_output(
            [*compose, "compose.yaml", "config", "--format", "json"], cwd=root, env=env,
        )
        config = isolated_config(json.loads(upstream))
        (root / "shop.json").write_text(json.dumps(config), encoding="utf-8")
        print(f"Starting local project {project}", file=sys.stderr)
        try:
            run("up", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "missing",
                timeout=900)
            ids = run("ps", "-q").decode().split()
            check_shop(docker, project, ids)
            yield run
            subprocess.run([*docker, "stats", "--no-stream", "--format",
                            "{{.Name}} {{.MemUsage}} CPU {{.CPUPerc}}", *ids],
                           stdout=sys.stderr, timeout=30, check=True)
            run("stop", "--timeout", "10", timeout=120)
            check_stopped(docker, ids)
        finally:
            run("down", "--volumes", "--timeout", "10", timeout=120)
            print(f"Removed {project}", file=sys.stderr)
