"""Exercise the comparison runner on development examples only."""

import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.agent import compare
from scripts.agent.investigate import load_request, scripted


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "run.json"

    def saved(self):
        return json.loads(self.output.read_text(encoding="utf-8"))

    def test_fixed_order_fresh_evidence_and_offline_results(self):
        with patch("scripts.agent.local.prepare") as model:
            report = compare.run(self.output)
            model.assert_not_called()
        self.assertEqual(self.saved(), report)
        self.assertEqual(report["mode"], "development")
        self.assertTrue(report["complete"])
        slots = report["slots"]
        self.assertEqual(len(slots), 24)
        self.assertEqual(len({s["input_sha256"] for s in slots}), 12)
        for i, (rule, script) in enumerate(zip(slots[::2], slots[1::2], strict=True)):
            view = ("complete", "incomplete", "conflict")[i // 4]
            case = i % 4 + 1
            request, data = load_request(case, view)
            self.assertEqual((rule["method"], script["method"]), ("rules", "scripted"))
            self.assertEqual(rule["reference_sha256"], script["reference_sha256"])
            for row in (rule, script):
                self.assertEqual((row["pair"], row["case"], row["view"]), (i + 1, case, view))
                self.assertEqual(row["request"], request)
                self.assertEqual(row["input_sha256"], compare.digest(data))
                self.assertEqual((row["point"], row["state"]), (1, "completed"))
                self.assertGreaterEqual(row["elapsed_ms"], 0)
                self.assertNotIn("observations", row)
            self.assertNotIn("turns", rule)
            self.assertNotIn("inspections", script)
        summary = report["summary"]
        self.assertEqual(summary["both_correct"], list(range(1, 13)))
        self.assertEqual(summary["rules"]["paired_records"], 46)
        self.assertEqual(summary["scripted"]["paired_records"], 22)
        self.assertEqual(summary["scripted"]["turns"], 34)
        self.assertEqual(summary["scripted"]["unavailable"], 2)

    def test_no_retry_safe_review_and_no_credit_for_skipped_work(self):
        replies = iter([
            '{"decision":"repeated_lookups","cite":[2],"request":"none"}',
            '{"read":8}', TimeoutError("private"),
            '{"read":5}', '{"read":5}',
            '{"decision":"review","cite":[5],"request":"interval"}',
            "private",
            OSError("private"),
        ])

        def choose(text):
            action = next(replies, None)
            if isinstance(action, Exception):
                raise action
            return scripted(text) if action is None else action

        with patch.object(compare, "scripted", choose):
            report = compare.run()
        self.assertTrue(report["complete"])
        self.assertNotIn("private", json.dumps(report))
        scripts = report["slots"][1::2]
        self.assertEqual(scripts[0]["proposal"]["decision"], "repeated_lookups")
        self.assertEqual(scripts[0]["decision"], "review")
        self.assertEqual(scripts[1]["reads_completed"], [8])
        self.assertEqual(scripts[2]["reads_requested"], 2)
        self.assertEqual(scripts[2]["reads_completed"], [5])
        summary = report["summary"]
        stats = summary["scripted"]
        self.assertEqual(stats["point"], 6)
        self.assertEqual(stats["failures"], {"unsupported diagnosis": 1, "timeout": 1,
                                             "denied read": 1, "invalid referral": 1,
                                             "invalid action": 1, "local runtime": 1})
        self.assertEqual(stats["median_ms"], median(row["elapsed_ms"] for row in scripts))
        self.assertEqual(stats["false_alarm"], 1)
        self.assertEqual(stats["unsupported"], 1)
        self.assertEqual(stats["missed_fault"], 2)
        self.assertEqual(stats["missed_referral"], 2)
        self.assertEqual(stats["unnecessary_referral"], 1)
        self.assertEqual(summary["both_correct"], [7, 8, 9, 10, 11, 12])
        self.assertEqual(stats["paired_records"], 6)
        self.assertEqual(summary["rules"]["paired_records"], 26)

    def test_interruption_after_one_read_stops_both_methods_and_preserves_partial_counts(self):
        with patch.object(compare, "scripted", side_effect=['{"read":4}', KeyboardInterrupt]) as choose:
            report = compare.run(self.output)
        self.assertEqual(choose.call_count, 2)
        self.assertEqual(self.saved(), report)
        self.assertFalse(report["complete"])
        self.assertEqual(report["stop"], "interrupted")
        first, current, *rest = report["slots"]
        self.assertEqual(first["point"], 1)
        self.assertEqual(current["state"], "interrupted")
        self.assertEqual(current["point"], 0)
        self.assertEqual(current["turns"], 2)
        self.assertEqual(current["reads_completed"], [4])
        self.assertTrue(all(row["state"] == "unstarted" for row in rest))
        for method in ("rules", "scripted"):
            stats = report["summary"][method]
            self.assertEqual((stats["planned"], stats["started"]), (12, 1))
            self.assertEqual(stats["paired_records"], 0)
        self.assertEqual(report["summary"]["scripted"]["median_ms"], current["elapsed_ms"])

    def test_abrupt_exit_leaves_a_zero_and_unknown_counts_without_overwriting(self):
        with patch.object(compare, "scripted", side_effect=SystemExit), self.assertRaises(SystemExit):
            compare.run(self.output)
        report = self.saved()
        self.assertFalse(report["complete"])
        self.assertEqual(report["slots"][0]["point"], 1)
        self.assertEqual(report["slots"][1]["state"], "interrupted")
        self.assertEqual(report["slots"][2]["state"], "unstarted")
        stats = report["summary"]["scripted"]
        self.assertEqual(stats["missing_ms"], [1])
        self.assertEqual(stats["missing_counts"], [1])
        self.assertIsNone(stats["median_ms"])
        self.assertEqual(stats["failures"], {"interrupted": 1})
        with self.assertRaises(FileExistsError):
            compare.run(self.output)
        self.assertEqual(self.saved(), report)

    def test_write_failure_preserves_the_previous_snapshot_and_stops_dispatch(self):
        def fail_write(text):
            replace.side_effect = OSError("disk full")
            return scripted(text)

        with patch.object(compare.os, "replace", wraps=compare.os.replace) as replace, \
                patch.object(compare, "scripted", fail_write), \
                patch.object(compare, "check_snapshot", wraps=compare.check_snapshot) as rule, \
                self.assertRaises(OSError):
            compare.run(self.output)
        rule.assert_called_once()
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])
        first, current, *rest = self.saved()["slots"]
        self.assertEqual(first["point"], 1)
        self.assertEqual(current["state"], "interrupted")
        self.assertTrue(all(row["state"] == "unstarted" for row in rest))

    def test_unverifiable_result_stops_the_run_without_leaking_error_details(self):
        with patch.object(compare, "score", side_effect=ValueError("private")):
            report = compare.run(self.output)
        self.assertFalse(report["complete"])
        self.assertEqual(report["stop"], "verification failed")
        self.assertEqual(report["slots"][0]["point"], 0)
        self.assertEqual(report["slots"][1]["state"], "unstarted")
        self.assertNotIn("private", self.output.read_text(encoding="utf-8"))

    def test_changed_evidence_before_second_method_stops_without_dispatch(self):
        def changed(case, view):
            request, data = load_request(case, view)
            if rule.called:
                data["events"][1]["items"].reverse()
            return request, data

        with patch.object(compare, "check_snapshot", wraps=compare.check_snapshot) as rule, \
                patch.object(compare, "load_request", changed), patch.object(compare, "scripted") as choose:
            report = compare.run()
        choose.assert_not_called()
        self.assertFalse(report["complete"])
        self.assertEqual(report["stop"], "input or reference changed")
        self.assertEqual(report["slots"][0]["point"], 1)
        self.assertTrue(all(row["state"] == "unstarted" for row in report["slots"][1:]))

    def test_reject_duplicate_projections_even_with_distinct_request_ids(self):
        _, data = load_request(1, "complete")
        reordered = dict(reversed(list(data.items())))
        with patch.object(compare, "load_request", side_effect=[("a", data), ("b", reordered)]), \
                self.assertRaisesRegex(ValueError, "Duplicate"):
            compare.run(self.output)
        self.assertFalse(self.output.exists())

    def test_stop_before_dispatch_on_changed_method_or_missing_source(self):
        for changed in ({"code_sha256": "changed"}, OSError("private"), KeyboardInterrupt):
            with patch.object(compare, "conditions", side_effect=[{}, changed]), \
                    patch.object(compare, "attempt") as attempt:
                report = compare.run()
            attempt.assert_not_called()
            self.assertFalse(report["complete"])
            self.assertNotIn("private", json.dumps(report))
            self.assertEqual(report["summary"]["rules"]["started"], 0)

    def test_cli_labels_the_script_and_refuses_to_replace_a_report(self):
        command = [sys.executable, "-m", "scripts.agent.compare", "--output", str(self.output)]
        run = subprocess.run(command, capture_output=True, check=True, text=True)
        self.assertIn("No model calls", run.stdout)
        self.assertIn("scripted | 12/12", run.stdout)
        data = self.output.read_bytes()
        again = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already exists", again.stderr)
        self.assertEqual(data, self.output.read_bytes())
