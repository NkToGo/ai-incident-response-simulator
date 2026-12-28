"""Verify isolation and cleanup without connecting to a Docker engine."""

import json
import os
import subprocess
import unittest
from unittest.mock import patch

from scripts.capture import stack


class StackTests(unittest.TestCase):
    def setUp(self):
        self.upstream = {"services": {name: {
            "image": pin.partition("@")[0], "ports": [1234], "container_name": name,
            "volumes": ["host:/host"], "build": ".", "restart": "always",
            "environment": {}, "deploy": {"resources": {"limits": {"memory": "128M"}}},
        } for name, pin in stack.IMAGES.items()}}
        self.upstream["services"]["other"] = {"image": "unrelated"}

    def test_only_checkout_dependencies_on_a_private_network(self):
        config = stack.isolated_config(self.upstream)
        self.assertEqual(config["networks"], {"default": {"internal": True}})
        self.assertEqual(set(config["services"]), {
            "astronomy-db", "cart", "checkout", "currency", "email", "flagd", "otel-collector",
            "payment", "product-catalog", "quote", "shipping", "valkey-cart",
        })
        for service in config["services"].values():
            self.assertRegex(service["image"], r"@sha256:[a-f0-9]{64}$")
            self.assertNotIn(":latest", service["image"])
            self.assertFalse(service.keys() & {"ports", "container_name", "build", "restart"})
            for mount in service.get("volumes", []):
                if mount != "signals:/signals":
                    self.assertTrue(mount.startswith("./") and mount.endswith(":ro"))
        self.assertEqual(config["volumes"]["signals"]["driver_opts"]["type"], "tmpfs")
        for name in ("checkout", "product-catalog"):
            self.assertEqual(config["services"][name]["mem_limit"], "64m")
        checkout = config["services"]["checkout"]["environment"]
        self.assertEqual(checkout["GRPC_GO_LOG_SEVERITY_LEVEL"], "info")
        self.assertEqual(checkout["OTEL_METRIC_EXPORT_INTERVAL"], "3000")
        self.assertTrue(config["services"]["payment"]["init"])
        self.assertEqual(config["services"]["payment"]["stop_signal"], "SIGINT")

    def test_only_the_requested_fault_changes_in_the_disposable_shop(self):
        def flags(routing="off", payment="off"):
            return {"flags": {"paymentUnreachable": {"defaultVariant": routing},
                              "paymentFailure": {"defaultVariant": payment},
                              "unrelated": {"defaultVariant": "off"}}}

        copies = []

        def inspect_inputs(command, *, cwd, env):
            path = cwd / "src/flagd/demo.flagd.json"
            copies.append((path, json.loads(path.read_bytes())))
            raise subprocess.CalledProcessError(1, command)

        for expected, options in (
            (flags(), {}),
            (flags(routing="on"), {"routing_failure": True}),
            (flags(payment="100%"), {"payment_failure": True}),
        ):
            with (patch.object(stack, "local_context", return_value="default"),
                  patch.object(stack, "read_pinned", return_value=json.dumps(flags())),
                  patch.object(subprocess, "check_output", side_effect=inspect_inputs),
                  self.assertRaises(subprocess.CalledProcessError)):
                with stack.shop(None, **options):
                    self.fail("No container should start.")
            path, observed = copies.pop()
            self.assertEqual(observed, expected)
            self.assertFalse(path.exists())

    def test_two_failures_cannot_be_enabled_together(self):
        with patch.object(stack, "local_context") as context, self.assertRaises(ValueError):
            with stack.shop(None, routing_failure=True, payment_failure=True):
                self.fail("Conflicting requests cannot start a shop.")
        context.assert_not_called()

    def test_wrong_service_version_and_remote_engines_are_rejected(self):
        self.upstream["services"]["cart"]["image"] = "different"
        with self.assertRaises(ValueError):
            stack.isolated_config(self.upstream)
        with patch.dict(os.environ, {"DOCKER_HOST": "tcp://example.invalid"}):
            with self.assertRaises(ValueError):
                stack.local_context()
        with patch.dict(os.environ, {"DOCKER_HOST": ""}), patch.object(
            subprocess, "check_output", side_effect=["remote", "ssh://example.invalid"]
        ), self.assertRaises(ValueError):
            stack.local_context()

    def test_normal_signals_pass_but_forced_shutdown_fails(self):
        state = {"Status": "exited", "OOMKilled": False, "ExitCode": 130}
        config = {"Labels": {"com.docker.compose.service": "payment"}}
        result = [{"Config": config, "State": state}]
        with patch.object(subprocess, "check_output") as inspect:
            inspect.return_value = json.dumps(result)
            stack.check_stopped(["docker"], ["example"])
            for change in ({"ExitCode": 137}, {"OOMKilled": True}, {"Status": "running"}):
                with patch.dict(state, change), self.assertRaises(RuntimeError):
                    inspect.return_value = json.dumps(result)
                    stack.check_stopped(["docker"], ["example"])

    def test_failed_start_cleans_up_only_the_generated_project(self):
        failure = subprocess.CalledProcessError(1, ["up"])
        with (patch.object(stack, "local_context", return_value="default"),
              patch.object(stack, "read_pinned", return_value=""),
              patch.dict(os.environ, {"PAYMENT_ADDR": "outside", "COMPOSE_PROJECT_NAME": "other"}),
              patch.object(subprocess, "check_output",
                           side_effect=[json.dumps(self.upstream), failure, b""]) as invoke,
              patch("sys.stderr"), self.assertRaises(subprocess.CalledProcessError)):
            with stack.shop(None):
                self.fail("A failed startup cannot run a request.")
        config, up, down = invoke.call_args_list
        self.assertNotIn("PAYMENT_ADDR", config.kwargs["env"])
        self.assertNotIn("COMPOSE_PROJECT_NAME", config.kwargs["env"])
        self.assertEqual(config.kwargs["env"]["DEMO_VERSION"], "3.2.0")
        command = up.args[0]
        self.assertRegex(command[command.index("-p") + 1], "^checkout-[0-9a-f]{16}$")
        self.assertEqual(command[:command.index("up")], down.args[0][:down.args[0].index("down")])
        self.assertIn("--volumes", down.args[0])
