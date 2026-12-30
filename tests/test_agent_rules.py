"""Exercise the shop rules on the development recordings and controlled views."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.agent import EXAMPLE, SECOND
from scripts.agent.evidence import RECORDINGS, VIEWS, project, read_recording
from scripts.agent.rules import repetition, reports, timing
from scripts.agent.timing import PAIR


def observations(path):
    return project(read_recording(path, RECORDINGS[path]), "complete")


class EvidenceTests(unittest.TestCase):
    def test_pinned_input_allows_line_endings_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "copy.json"
            data = EXAMPLE.read_bytes().replace(b"\r\n", b"\n")
            path.write_bytes(data.replace(b"\n", b"\r\n"))
            self.assertEqual(read_recording(path, RECORDINGS[EXAMPLE]), json.loads(data))
            path.write_bytes(data + b" ")
            with self.assertRaises(ValueError):
                read_recording(path, RECORDINGS[EXAMPLE])

    def test_validate_original_joins_even_for_hidden_events(self):
        for path, digest in RECORDINGS.items():
            source = read_recording(path, digest)
            source["events"][-1]["request"] = "0" * 12
            for view in VIEWS:
                with self.assertRaises(ValueError):
                    project(source, view)

    def test_local_references_and_views_do_not_expose_conditions(self):
        for path, digest in RECORDINGS.items():
            source = read_recording(path, digest)
            before = copy.deepcopy(source)
            for view in VIEWS:
                seen = project(source, view)
                self.assertEqual(source, before)
                data = json.dumps(seen)
                self.assertNotIn(json.dumps(view), data)
                for value in [source["request"], path.name, "decision", "diagnosis", "delay_ms",
                              "aiSlowResponse", "aiRunawayAgent", "shared", "status"]:
                    self.assertNotIn(value, data)
                for row in source["events"]:
                    if "call" in row:
                        self.assertNotIn(row["call"], data)
            self.assertEqual(source, before)

    def test_reports_cite_events_in_the_visible_request(self):
        expected = ["no_alert", "repeated_lookups", "no_alert", "slow_model"]
        for view in VIEWS:
            rows = reports(view)
            self.assertEqual(len({r["request"] for r in rows}), 4)
            self.assertEqual([r["finding"]["decision"] for r in rows],
                             expected if view == "complete" else ["review"] * 4)
            for report in rows:
                result = report["finding"]
                self.assertTrue(result["cite"])
                for n in result["cite"]:
                    self.assertIn(n, range(1, len(report["observations"]["events"]) + 1))
                if view != "complete":
                    self.assertTrue(result["follow_up"])

    def test_json_cli_returns_the_selected_observations(self):
        result = subprocess.run([sys.executable, "-m", "scripts.agent.rules", "--view",
                                 "conflict", "--json"], check=True, capture_output=True)
        self.assertEqual(json.loads(result.stdout), reports("conflict"))


class RepetitionTests(unittest.TestCase):
    def setUp(self):
        self.seen = observations(SECOND)
        self.events = self.seen["events"]

    def test_unchanged_results_after_both_products_count(self):
        self.assertEqual(repetition(observations(EXAMPLE))["decision"], "no_alert")
        self.assertEqual(repetition(self.seen)["cite"], [2, 4, 6, 8, 9])
        # A single refresh followed by an answer stays under the rule's threshold.
        self.seen["events"] = self.events[:6] + [{"event": "answered"}]
        self.assertEqual(repetition(self.seen)["decision"], "no_alert")

    def test_no_guess_from_partial_request_or_duplicated_return(self):
        for limit in range(1, len(self.events)):
            result = repetition({**self.seen, "events": self.events[:limit]})
            self.assertEqual(result["decision"], "review")
            if limit % 2:
                self.assertEqual(result["cite"], [limit])
        self.events[7]["call"] = self.events[3]["call"]
        self.assertEqual(repetition(self.seen)["decision"], "review")

    def test_same_tool_without_progress_on_both_products_needs_review(self):
        for request, response in zip(self.events[::2], self.events[1::2]):
            request["product"] = self.events[0]["product"]
            response["items"] = self.events[1]["items"]
        self.assertEqual(repetition(self.seen)["decision"], "review")

    def test_changed_items_cannot_count_as_an_unchanged_return(self):
        self.events[5]["items"] = self.events[3]["items"]
        result = repetition(self.seen)
        self.assertEqual(result["decision"], "review")
        self.assertEqual(result["cite"], [2, 6])

    def test_missing_product_or_reused_call_cannot_support_a_repeat(self):
        self.assertEqual(repetition({"events": self.events})["decision"], "review")
        for field in ("call", "tool", "items"):
            altered = copy.deepcopy(self.seen)
            del altered["events"][5][field]
            self.assertEqual(repetition(altered)["decision"], "review")
        self.events[4]["call"] = self.events[5]["call"] = 1
        self.assertEqual(repetition(self.seen)["decision"], "review")


class TimingTests(unittest.TestCase):
    def decision(self, lengths, other=0):
        seen = observations(PAIR[0])
        cursor = 0
        for event, length in zip(seen["events"], lengths, strict=True):
            event["span"].update(start_us=cursor, end_us=cursor + length)
            cursor += length
        seen["elapsed_us"] = cursor + other
        return timing(seen)

    def test_inclusive_half_second_and_strict_majority(self):
        self.assertEqual(self.decision([1, 1, 1, 1, 499995])["decision"], "no_alert")
        self.assertEqual(self.decision([1, 1, 1, 1, 499996])["decision"], "review")
        spans = [1, 1, 1, 1, 500000]
        self.assertEqual(self.decision(spans, 499995)["decision"], "slow_model")
        self.assertEqual(self.decision(spans, 499996)["decision"], "review")

    def test_wrong_component_or_split_time_cannot_blame_the_model(self):
        tool = self.decision([1, 1, 1, 500000, 1])
        self.assertEqual((tool["decision"], tool["cite"]), ("slow_tool", [4]))
        self.assertEqual(self.decision([1] * 5, 500000)["decision"], "review")
        self.assertEqual(self.decision([1, 500000, 1, 1, 700000])["decision"], "review")
        self.assertEqual(self.decision([1, 1, 1, 1, 700000], 500000)["decision"], "review")

    def test_invalid_times_take_precedence_over_thresholds(self):
        for path in PAIR:
            seen = observations(path)
            seen["events"][-1]["span"]["start_us"] = 0
            self.assertEqual(timing(seen)["decision"], "review")
            self.assertEqual(timing({"elapsed_us": seen["elapsed_us"]})["decision"], "review")
            self.assertEqual(timing({"events": seen["events"]})["decision"], "review")
