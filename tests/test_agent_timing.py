"""Check recorded and partial shop agent timing without a running shop."""

import copy
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.agent import capture, unique_fields
from scripts.agent.timing import PAIR, compare, intervals


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = [json.loads(p.read_bytes(), object_pairs_hook=unique_fields) for p in PAIR]
        self.rows = self.b["events"]

    def test_recorded_pair_accounts_for_the_complete_request(self):
        view = compare(self.a, self.b)
        self.assertIn("event 5 (model)", view)
        self.assertIn("Lens Cleaning Kit", view)
        self.assertIn(self.b["request"], view)
        for record in (self.a, self.b):
            spans = [event["span"] for event in record["events"]]
            gaps = spans[0]["start_us"] + record["elapsed_us"] - spans[-1]["end_us"]
            gaps += sum(y["start_us"] - x["end_us"] for x, y in zip(spans, spans[1:]))
            self.assertEqual(sum(intervals(record)) + gaps, record["elapsed_us"])
            self.assertIn(f"{gaps/1000:.3f}", view)
        self.assertEqual(view, compare(self.a, self.b, through=5))

    def test_total_does_not_identify_a_component(self):
        before = compare(self.a, self.b, totals_only=True)
        self.assertIn("Handler total", before)
        self.assertNotIn("Largest increase", before)
        del self.b["events"]
        self.assertEqual(compare(self.a, self.b, totals_only=True), before)
        with self.assertRaises(ValueError):
            compare(self.a, self.b)

    def test_prefix_does_not_use_later_measurements(self):
        for limit in range(1, 5):
            view = compare(self.a, self.b, through=limit)
            self.assertNotIn("Handler total", view)
            self.assertNotIn("Largest increase", view)
            self.assertNotIn("Lens Cleaning Kit", view)
            self.assertEqual("unconfirmed" in view, limit % 2 == 1)
            prefix = {**self.b, "events": self.rows[:limit]}
            del prefix["elapsed_us"]
            self.assertEqual(view, compare(self.a, prefix, through=limit))
        for limit in (0, True, 6, 2.5):
            with self.assertRaises(ValueError):
                compare(self.a, self.b, through=limit)

    def test_same_total_can_hide_a_slow_tool_or_time_outside_calls(self):
        # Extend one interval and shift every subsequent interval by the same amount.
        cases = [(3, "event 4 (tool)"), (4, "event 5 (model)"), (5, "other handler time")]
        for index, source in cases:
            changed = copy.deepcopy(self.a)
            changed["request"] = self.b["request"]
            changed["elapsed_us"] += 500_000
            for i, event in enumerate(changed["events"]):
                event["request"] = changed["request"]
                if i > index:
                    event["span"]["start_us"] += 500_000
                if i >= index:
                    event["span"]["end_us"] += 500_000
            for pair in [(self.a, changed), (changed, self.a)]:
                self.assertIn(f"{source} | 500.000 ms", compare(*pair))
                self.assertNotIn(source, compare(*pair, totals_only=True))

    def test_equal_totals_and_ties_do_not_single_out_one_call(self):
        for first, second in zip(self.a["events"], self.rows):
            second["span"] = first["span"].copy()
        self.b["elapsed_us"] = self.a["elapsed_us"]
        self.assertIn("same total time", compare(self.a, self.b))
        self.b["elapsed_us"] += 200_000
        self.rows[-1]["span"]["end_us"] += 100_000
        self.assertIn("share the largest increase", compare(self.a, self.b))

    def test_bad_clocks_and_overlaps_require_review(self):
        span = self.rows[2]["span"]
        for fields in [{"start_us": x} for x in (-1, True, None, 1.0, "2")] + [
            {"start_us": self.rows[1]["span"]["end_us"] - 1},
            {"end_us": span["start_us"]},
            {"end_us": span["start_us"] - 1},
            {"kind": "tool"}, {"extra": "untrusted"},
        ]:
            with self.subTest(fields=fields), patch.dict(span, fields), \
                    self.assertRaises(ValueError):
                intervals(self.b)
        for value in (self.rows[-1]["span"]["end_us"] - 1, 60_000_001, True, 1.0, None):
            with patch.dict(self.b, elapsed_us=value), self.assertRaises(ValueError):
                intervals(self.b)

    def test_missing_or_unrelated_evidence_requires_review(self):
        with self.assertRaises(ValueError):
            compare(self.a, self.a)
        for i, event in enumerate(self.rows):
            with self.assertRaises(ValueError):
                intervals({**self.b, "events": self.rows[:i]})
            with patch.dict(event, request=self.a["request"]), self.assertRaises(ValueError):
                intervals(self.b)
            with patch.dict(event, span=None), self.assertRaises(ValueError):
                intervals(self.b)
        for index, fields in [(0, {"product": self.rows[2]["product"]}),
                              (1, {"call": self.rows[3]["call"]}),
                              (3, {"items": []}), (4, {"shared": []})]:
            with patch.dict(self.rows[index], fields), self.assertRaises(ValueError):
                intervals(self.b)

    def test_cli_with_supplied_paths(self):
        result = subprocess.run([sys.executable, "-m", "scripts.agent.timing", *PAIR],
                                capture_output=True, check=True, text=True)
        self.assertEqual(result.stdout.strip(), compare(self.a, self.b))

    @patch.object(capture, "local_context", return_value="local")
    @patch.object(subprocess, "run")
    def test_timing_mode_checks_the_record_before_returning_it(self, process, context):
        for mode, record in zip(("ordinary", "delayed"), (self.a, self.b)):
            process.return_value.stdout = json.dumps(record)
            self.assertEqual(capture.capture(timing=mode), record)
            command = process.call_args.args[0]
            self.assertEqual(command[-2:], ["--timing", mode])
            self.assertEqual(command[command.index("--network") + 1], "none")
        process.return_value.stdout = json.dumps({**self.b, "elapsed_us": 1})
        with self.assertRaises(ValueError):
            capture.capture(timing="delayed")
        with self.assertRaises(ValueError):
            capture.capture(repeat=True, timing="ordinary")
