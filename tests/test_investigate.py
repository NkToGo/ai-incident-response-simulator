"""Exercise the investigation boundary without Docker or model weights."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.investigate import investigate, rules, local
from scripts.investigate.evidence import evidence, project, RECORDINGS


def script(*actions):
    replies = iter(actions)
    return lambda observations: json.dumps(next(replies))


def read(group):
    return {"read": group}


def routing(*cites):
    return {"decision": "routing", "cite": list(cites), "request": "none"}


class EvidenceTests(unittest.TestCase):
    def test_equal_initial_inputs_and_scoped_reads(self):
        for order in RECORDINGS:
            prompts = []
            replies = script(read("payment"), read("charge"), read("dial"),
                             {"decision": "review", "cite": ["checkout"], "request": "charge"})

            def choose(text):
                prompts.append(json.loads(text))
                return replies(text)

            result = investigate(evidence(order, "alert-only"), choose)
            self.assertEqual(prompts[0], {"checkout": {
                "PlaceOrder": 13, "response": 13, "event": "failed to charge card",
                "server.address": "payment:50051",
            }})
            for index, key in enumerate(("payment", "charge", "dial")):
                self.assertEqual(prompts[index + 1], {**prompts[index], key: None})
            self.assertIsNone(result["failure"])
            self.assertEqual(result["turns"], 4)

    def test_no_identifiers_or_control_data_in_views(self):
        for order, (path, _) in RECORDINGS.items():
            raw = json.loads(path.read_bytes())
            text = json.dumps(evidence(order, "complete"))
            for value in [raw["receipt"]["trace"], raw["receipt"]["span"],
                          *(span["span"] for span in raw["spans"]),
                          "checkout.json", "decision", "synthetic", "flag", "routing"]:
                self.assertNotIn(value, text)

    def test_reject_foreign_records_wrong_parents_and_extra_data_before_projection(self):
        payment = json.loads(RECORDINGS[2][0].read_bytes())
        other = json.loads(RECORDINGS[1][0].read_bytes())
        for record in [payment["receipt"], *payment["spans"], payment["log"],
                       payment["metric"]["exemplar"], *payment["payment_logs"]]:
            with patch.dict(record, trace=other["receipt"]["trace"]), self.assertRaises(ValueError):
                project(payment)
            with patch.dict(record, extra="untrusted"), self.assertRaises(ValueError):
                project(payment)
        for span in payment["spans"]:
            with patch.dict(span, parent=span["span"]), self.assertRaises(ValueError):
                project(payment)

    def test_valid_but_unpinned_recording_is_rejected(self):
        path, _ = RECORDINGS[1]
        data = path.read_bytes().replace(b"badAddress", b"elsewhere")
        with patch.object(type(path), "read_bytes", return_value=data), self.assertRaises(ValueError):
            evidence(1, "complete")

    def test_withheld_evidence_is_absent_and_conflicts_do_not_change_source(self):
        for order, support in [(1, "dial"), (2, "payment")]:
            original = evidence(order, "complete")
            self.assertNotIn(support, evidence(order, "no-support"))
            self.assertNotIn("charge", evidence(order, "no-charge"))
            self.assertNotEqual(original[support], evidence(order, "conflict")[support])
            self.assertEqual(original, evidence(order, "complete"))


class InvestigationTests(unittest.TestCase):
    def test_rules_follow_only_the_relevant_branch_or_request_evidence(self):
        for order, support, decision in [(1, "dial", "routing"), (2, "payment", "payment")]:
            for view in ("complete", "conflict", "no-charge", "no-support", "alert-only"):
                with self.subTest(order=order, view=view):
                    result = investigate(evidence(order, view), rules)
                    missing_call = view in ("no-charge", "alert-only")
                    self.assertIsNone(result["failure"])
                    self.assertEqual(result["reads_completed"],
                                     ["charge"] if missing_call else ["charge", support])
                    self.assertEqual(result["decision"], decision if view == "complete" else "review")
                    self.assertEqual(result["proposal"]["request"], "none" if view == "complete"
                                     else "charge" if missing_call else support)

    def test_script_can_choose_a_different_order_and_cite_only_observed_evidence(self):
        choose = script(read("payment"), read("dial"), read("charge"),
                        routing("checkout", "dial", "charge"))
        result = investigate(evidence(1, "complete"), choose)
        self.assertEqual(result["reads_completed"], ["payment", "dial", "charge"])
        self.assertEqual(result["decision"], "routing")
        self.assertFalse(result["unsupported"])
        self.assertIsNone(result["failure"])

    def test_keep_unsupported_proposal_but_block_its_release(self):
        claim = routing("checkout", "charge", "dial")
        for view, actions in [
            ("complete", [claim]),
            ("complete", [read("charge"), claim]),
            ("complete", [read("charge"), read("dial"), routing("checkout", "dial")]),
            ("complete", [read("charge"), read("dial"), routing("checkout", "dial", "dial")]),
            ("no-support", [read("charge"), read("dial"), claim]),
            ("no-charge", [read("charge"), read("dial"), claim]),
            ("conflict", [read("charge"), read("dial"), claim]),
            ("conflict", [read("charge"), read("payment"), {
                "decision": "payment", "cite": ["checkout", "charge", "payment"], "request": "none"
            }]),
        ]:
            order = 2 if actions[-1]["decision"] == "payment" else 1
            result = investigate(evidence(order, view), script(*actions))
            self.assertEqual(result["proposal"], actions[-1])
            self.assertTrue(result["unsupported"])
            self.assertEqual(result["decision"], "review")
            self.assertEqual(result["failure"], "unsupported diagnosis")

    def test_reject_unknown_repeated_and_parameterized_tools(self):
        for action in (read("../source.json"), read("restart"), read("checkout"), read([]),
                       {"read": "payment", "trace": "other"}, read("charge")):
            result = investigate(evidence(1, "complete"), script(read("charge"), action))
            self.assertEqual(result["reads_requested"], 2)
            self.assertEqual(result["reads_completed"], ["charge"])
            self.assertEqual(result["failure"], "denied read")
            self.assertNotIn("source.json", json.dumps(result))

    def test_malformed_actions_and_referrals_fail_closed(self):
        for reply in ('{"read":"charge","read":"payment"}', "null", "x" * 513,
                      '{"decision":"review","cite":["checkout"],"request":"none"}',
                      '{"decision":"review","cite":["payment"],"request":"charge"}',
                      '{"decision":"review","cite":["checkout"],"request":"untrusted"}'):
            result = investigate(evidence(2, "complete"), lambda _: reply)
            self.assertTrue(result["failure"])
            self.assertEqual(result["decision"], "review")
            self.assertNotIn("untrusted", json.dumps(result))

    def test_runtime_failures_have_no_retry_or_diagnostic_payload(self):
        for error in (subprocess.TimeoutExpired("untrusted", 60), OSError("untrusted")):
            def fail(text):
                raise error
            result = investigate(evidence(2, "complete"), fail)
            self.assertEqual(result["turns"], 1)
            self.assertIsNone(result["proposal"])
            self.assertTrue(result["failure"])
            self.assertNotIn("untrusted", json.dumps(result))

    def test_cli_prints_only_opened_groups(self):
        completed = subprocess.run([sys.executable, "-m", "scripts.investigate", "--order", "2",
                                    "--view", "no-charge"], capture_output=True, check=True)
        result = json.loads(completed.stdout)
        self.assertEqual(set(result["observations"]), {"checkout", "charge"})
        self.assertEqual(result["proposal"]["request"], "charge")


class LocalTests(unittest.TestCase):
    def test_only_unread_checks_are_offered(self):
        menu = local.grammar({"checkout": {}, "dial": None}).splitlines()[0]
        self.assertIn("charge", menu)
        self.assertIn("payment", menu)
        self.assertNotIn("dial", menu)
        self.assertEqual(local.grammar(["dial", "payment", "charge"]).splitlines()[0],
                         "root ::= finish")

    def test_refuse_remote_engine_and_wrong_weights(self):
        with patch.dict(os.environ, DOCKER_HOST="tcp://example.invalid"), \
                patch.object(subprocess, "run") as process:
            with self.assertRaises(ValueError):
                local.local_context()
            with self.assertRaises(ValueError):
                local.prepare(__file__)
            process.assert_not_called()

    @patch.object(local, "local_context", return_value="local")
    @patch.object(local, "WEIGHTS", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    def test_only_read_only_weights_mounted_and_evidence_on_stdin(self, context):
        with patch.object(subprocess, "run") as process:
            process.return_value.stdout = b'{"read":"charge"}\n[end of text]\n'
            choose = local.prepare(__file__)
            groups = evidence(2, "complete")
            text = json.dumps({"checkout": groups["checkout"]})
            self.assertEqual(choose(text), '{"read":"charge"}')
            command = process.call_args.args[0]
            for flag, value in [("--network", "none"), ("--pull", "never"),
                                ("--log-driver", "none"), ("--context", "local")]:
                self.assertEqual(command[command.index(flag) + 1], value)
            self.assertIn("--read-only", command)
            self.assertIn(local.IMAGE, command)
            self.assertEqual(command.count("--mount"), 1)
            self.assertTrue(command[command.index("--mount") + 1].endswith("model.gguf,readonly"))
            self.assertNotIn(text, " ".join(command))
            prompt = process.call_args.kwargs["input"].decode()
            self.assertIn(text, prompt)
            self.assertNotIn("Invalid token", prompt)
            self.assertNotIn(__file__, prompt)

    @patch.object(local, "local_context", return_value="local")
    @patch.object(local, "WEIGHTS", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    def test_timeout_removes_only_the_assigned_container(self, context):
        with patch.object(subprocess, "run") as process:
            process.side_effect = [None, subprocess.TimeoutExpired("docker", 60), None]
            result = investigate(evidence(1, "complete"), local.prepare(__file__))
            self.assertEqual(result["failure"], "timeout")
            self.assertEqual(process.call_count, 3)
            command = process.call_args_list[1].args[0]
            name = command[command.index("--name") + 1]
            self.assertEqual(process.call_args.args[0], ["docker", "--context", "local",
                                                        "rm", "-f", name])
