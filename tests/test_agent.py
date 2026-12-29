"""Check the two-product control without a running shop or a model."""

import json
from types import SimpleNamespace
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.agent import EXAMPLE, SUGGESTIONS, TOOL, replay, unique_fields
from scripts.agent import capture, observe


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(EXAMPLE.read_bytes(), object_pairs_hook=unique_fields)
        self.events = self.record["events"]

    def test_compare_two_distinct_products(self):
        text = replay(self.record)
        self.assertIn("2 requested | 2 completed", text)
        self.assertIn("Shared suggestion: Lens Cleaning Kit", text)
        for event in (self.events[0], self.events[2]):
            self.assertEqual(text.count(event["call"]), 2)
            self.assertIn(event["product"], text)

    def test_cutoffs_count_only_matched_returns(self):
        for limit in range(1, 5):
            text = replay(self.record, limit)
            self.assertIn(f"{(limit + 1) // 2} requested | {limit // 2} completed", text)
            self.assertNotIn("Shared suggestion", text)
            if limit % 2:
                self.assertIn("Completion is unconfirmed", text)
        self.assertEqual(replay(self.record, 5), replay(self.record))
        for limit in (0, -1, 6, True):
            with self.assertRaises(ValueError):
                replay(self.record, limit)

    def test_later_evidence_cannot_change_an_earlier_view(self):
        before = replay(self.record, 3)
        self.events[3]["items"] = ["untrusted"]
        self.assertEqual(replay(self.record, 3), before)
        self.assertNotIn("Solar System Color Imager", before)
        with self.assertRaises(ValueError):
            replay(self.record)

    def test_incomplete_files_do_not_pass_as_full_runs(self):
        for i in range(len(self.events)):
            with self.assertRaises(ValueError):
                replay({**self.record, "events": self.events[:i]})
            with self.assertRaises(ValueError):
                replay({**self.record, "events": self.events[:i] + self.events[i + 1:]})

    def test_no_foreign_duplicate_or_disordered_events(self):
        for i, event in enumerate(self.events):
            with patch.dict(event, request="000000000000"), self.assertRaises(ValueError):
                replay(self.record)
            with self.assertRaises(ValueError):
                replay({**self.record, "events": self.events[:i] + [event] + self.events[i:]})
        for i in range(4):
            rows = self.events.copy()
            rows[i], rows[i + 1] = rows[i + 1], rows[i]
            with self.assertRaises(ValueError):
                replay({**self.record, "events": rows})

    def test_same_tool_name_is_insufficient(self):
        for index, fields in [
            (0, {"tool": "other"}),
            (1, {"call": self.events[2]["call"]}),
            (2, {"call": self.events[0]["call"]}),
            (2, {"product": self.events[0]["product"]}),
            (3, {"items": self.events[1]["items"]}),
            (3, {"tool": "other"}),
            (4, {"shared": []}),
        ]:
            with self.subTest(index=index), patch.dict(self.events[index], fields), \
                    self.assertRaises(ValueError):
                replay(self.record)

    def test_strict_record_shapes(self):
        for target in [self.record, *self.events]:
            with patch.dict(target, extra="untrusted"), self.assertRaises(ValueError):
                replay(self.record)
        with self.assertRaises(ValueError):
            json.loads('{"call": "first", "call": "last"}', object_pairs_hook=unique_fields)

    def test_cli_partial_view(self):
        result = subprocess.run([sys.executable, "-m", "scripts.agent", "--through", "3"],
                                capture_output=True, check=True, text=True)
        self.assertEqual(result.stdout.strip(), replay(self.record, 3))


class CaptureTests(unittest.TestCase):
    @patch.object(capture, "local_context", return_value="local")
    @patch.object(subprocess, "run")
    def test_timeout_removes_only_the_assigned_container(self, process, context):
        process.side_effect = [subprocess.TimeoutExpired("docker", 60), None]
        with self.assertRaises(subprocess.TimeoutExpired):
            capture.capture()
        start, cleanup = process.call_args_list
        command = start.args[0]
        name = command[command.index("--name") + 1]
        self.assertRegex(name, r"^shop-comparison-[0-9a-f]{32}$")
        self.assertEqual(cleanup.args[0], ["docker", "--context", "local", "rm", "-f", name])

    def test_tool_error_strings_and_failed_messages_are_not_results(self):
        for status, content in [("error", "[]"), ("success", "Error fetching recommendations")]:
            with self.assertRaises(ValueError):
                observe.items(SimpleNamespace(status=status, content=content))

    def test_projection_checks_http_visits_and_drops_other_fields(self):
        product = next(iter(SUGGESTIONS))
        user = SimpleNamespace(type="human", id="a" * 32, content=json.dumps(list(SUGGESTIONS)))
        call = {"id": "b" * 12, "name": TOOL, "args": {"product_id": product}}
        choice = SimpleNamespace(type="ai", content="untrusted", tool_calls=[call])
        messages = [user, choice]
        for visits in ([], ["other"], [product, product]):
            with self.assertRaises(ValueError):
                observe.project(messages, visits)
        record = observe.project(messages, [product])
        self.assertNotIn("untrusted", json.dumps(record))
        self.assertEqual([e["event"] for e in record["events"]], ["requested"])
        self.assertIn("1 requested | 0 completed", replay(record, 1))
        with self.assertRaises(ValueError):
            replay(record)

    @patch.object(capture, "local_context", return_value="local")
    @patch.object(subprocess, "run")
    def test_isolated_capture_rejects_bad_results_before_publication(self, process, context):
        process.return_value.stdout = EXAMPLE.read_bytes()
        record = capture.capture()
        command = process.call_args.args[0]
        self.assertIn(capture.IMAGE, command)
        for key, value in [("--network", "none"), ("--pull", "never"), ("--cap-drop", "ALL"),
                           ("--log-driver", "none"), ("--context", "local")]:
            self.assertEqual(command[command.index(key) + 1], value)
        self.assertIn("--read-only", command)
        for option in ("--mount", "--volume", "--publish"):
            self.assertNotIn(option, command)
        self.assertEqual(json.loads(process.call_args.kwargs["input"]), SUGGESTIONS)
        record["events"][1]["items"] = []
        process.return_value.stdout = json.dumps(record)
        with self.assertRaises(ValueError):
            capture.capture()
