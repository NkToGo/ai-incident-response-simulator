"""Exercise the local agent investigator interface without Docker or model weights."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.agent import local
from scripts.agent.evidence import VIEWS
from scripts.agent.investigate import CASES, describe, investigate, main, open_request
from scripts.investigate import local as runner


class TurnTests(unittest.TestCase):
    def test_only_visible_events_and_unopened_reads_in_each_turn(self):
        for case in CASES:
            for view in VIEWS:
                _, seen, checks = open_request(case, view)
                while True:
                    system, data, grammar = local.turn(json.dumps(seen))
                    self.assertLessEqual(len(system.encode()) + len(data.encode()), 3072)
                    numbered = json.loads(data)
                    for n, row in enumerate(numbered["events"], 1):
                        self.assertEqual(row.pop("n"), n)
                    self.assertEqual(numbered, seen)
                    lines = grammar.splitlines()
                    read = [line for line in lines if line.startswith("read ::=")]
                    self.assertEqual("read" in lines[0], bool(checks))
                    self.assertEqual(len(read), int(bool(checks)))
                    if not checks:
                        break
                    self.assertEqual(list(map(int, re.findall(r'"(\d+)"', read[0]))), list(checks))
                    n, details = checks.popitem()
                    seen["events"][n - 1].update(details)

    def test_task_shapes_do_not_select_the_answer(self):
        for case in CASES:
            initial = [local.turn(json.dumps(open_request(case, v)[1])) for v in VIEWS]
            system, _, grammar = initial[0]
            self.assertEqual(initial[0], initial[2])  # Conflict is still hidden.
            self.assertIn("review", grammar)
            self.assertIn("no_alert", grammar)
            self.assertIn("none", grammar)
            self.assertNotIn("checkout", system)
            self.assertNotIn("routing", grammar)
            for key in ("repeated_lookups", "call_link", "return"):
                self.assertEqual(key in grammar, case < 3)
            for key in ("slow_model", "slow_tool", "interval", "clock"):
                self.assertEqual(key in grammar, case >= 3)
        # Missing and conflicting spans produce the same action menu after opening.
        menus = []
        for view in VIEWS:
            _, seen, checks = open_request(4, view)
            seen["events"][4].update(checks[5])
            menus.append(local.turn(json.dumps(seen))[2])
        self.assertEqual(len(set(menus)), 1)
        self.assertIn('read ::= "{\\"read\\":" ("1" | "2" | "3" | "4")', menus[0])

    def test_outsize_input_stops_before_generation(self):
        for events in ([], [{}] * 10, [{"event": "x" * 3072}]):
            with self.assertRaises(ValueError):
                local.turn(json.dumps({"events": events}))


class LocalTests(unittest.TestCase):
    @patch.object(runner, "WEIGHTS", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    @patch.object(runner, "local_context", return_value="local")
    def test_isolated_turns_use_agent_grammar_and_only_current_observations(self, context):
        with patch.object(subprocess, "run") as process:
            process.side_effect = [
                None,
                subprocess.CompletedProcess([], 0, stdout=b'{"read":5}\n[end of text]\n'),
                subprocess.CompletedProcess([], 0, stdout=(
                    b'{"decision":"review","cite":[5],"request":"interval"}')),
            ]
            result = investigate(4, "incomplete", local.prepare(__file__))
        self.assertEqual(result["reads_completed"], [5])
        self.assertIsNone(result["failure"])
        self.assertEqual(process.call_count, 3)
        for i, call in enumerate(process.call_args_list[1:]):
            command = call.args[0]
            self.assertEqual(command[command.index("--network") + 1], "none")
            self.assertEqual(command[command.index("--pull") + 1], "never")
            self.assertEqual(command[command.index("--log-driver") + 1], "none")
            self.assertIn("--read-only", command)
            self.assertEqual(command.count("--mount"), 1)
            self.assertTrue(command[command.index("--mount") + 1].endswith("/model.gguf,readonly"))
            self.assertIn(runner.IMAGE, command)
            self.assertEqual(command[command.index("-n") + 1], "96")
            self.assertEqual(call.kwargs["timeout"], 60)
            self.assertNotIn("elapsed_us", " ".join(command))
            prompt = call.kwargs["input"].decode()
            self.assertIn(local.TIMING, prompt)
            self.assertNotIn(runner.SYSTEM, prompt)
            self.assertNotIn(__file__, prompt)
            self.assertNotIn(result["request"], prompt)
            self.assertNotIn("incomplete", prompt)
            self.assertEqual('"span":null' in prompt, bool(i))
            self.assertIn("slow_tool", command[command.index("--grammar") + 1])

    def test_cli_requires_one_case_and_never_falls_back_to_script_on_setup_failure(self):
        with patch.object(local, "prepare", side_effect=ValueError("untrusted")) as prepare:
            for args in ([], ["--case", "1"]):
                with patch.object(sys, "argv", ["investigate", "--model", "unused", *args]), \
                        redirect_stderr(StringIO()), self.assertRaises(SystemExit) as stopped:
                    main()
                self.assertTrue(stopped.exception.code)
                self.assertNotIn("untrusted", str(stopped.exception))
            prepare.assert_called_once_with(Path("unused"))

    def test_cli_retains_a_blocked_local_proposal_and_exits_nonzero(self):
        def guess(text):
            return '{"decision":"slow_model","cite":[5],"request":"none"}'

        args = ["investigate", "--case", "4", "--model", "unused", "--json"]
        with patch.object(sys, "argv", args), patch.object(local, "prepare", return_value=guess), \
                redirect_stdout(StringIO()) as output, self.assertRaises(SystemExit) as stopped:
            main()
        self.assertEqual(stopped.exception.code, 1)
        report = json.loads(output.getvalue())
        self.assertEqual(report["investigator"], "local")
        result, = report["results"]
        self.assertEqual(result["proposal"]["decision"], "slow_model")
        self.assertEqual(result["failure"], "unsupported diagnosis")
        self.assertEqual(result["decision"], "review")
        self.assertEqual(result["turns"], 1)

    def test_blocked_citations_distinguish_requests_from_returns_and_absent_events(self):
        def guess(text):
            return '{"decision":"no_alert","cite":[1,2,9],"request":"none"}'

        result = investigate(1, "complete", guess)
        self.assertIn("1 (requested), 2 (completed), 9 (out of range)", describe(result))
        self.assertEqual(result["decision"], "review")
