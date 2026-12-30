"""Check the read-only investigator with scripted actions and recorded requests."""

import json
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from scripts.agent.evidence import VIEWS
from scripts.agent.investigate import CASES, investigate, scripted
from scripts.agent.rules import reports


def proposal(decision, cite, request="none"):
    return {"decision": decision, "cite": cite, "request": request}


def respond(case, reads, final, view="complete"):
    actions = iter([*({"read": n} for n in reads), final])
    return investigate(case, view, lambda _: json.dumps(next(actions)))


class EvidenceTests(unittest.TestCase):
    def test_validate_sources_before_invoking_responder(self):
        choose = Mock()
        with patch("pathlib.Path.read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            investigate(1, "complete", choose)
        for case, path in CASES.items():
            source = json.loads(path.read_bytes())
            source["events"][-1]["request"] = "0" * 12
            with patch("scripts.agent.investigate.read_recording", return_value=source), \
                    self.assertRaises(ValueError):
                investigate(case, "incomplete", choose)
        choose.assert_not_called()

    def test_all_reads_reconstruct_the_rule_inputs_in_each_view(self):
        for view in VIEWS:
            for case, report in enumerate(reports(view), 1):
                expected = report["observations"]
                events = expected["events"]
                timed = "elapsed_us" in expected
                reads = [n for n, row in enumerate(events, 1) if timed or row["event"] == "completed"]
                claim = investigate(case, view, scripted)["proposal"]
                result = respond(case, reads, claim, view)
                if timed and view == "incomplete":
                    events[-1]["span"] = None  # Explicitly unavailable after a read.
                self.assertEqual(result["observations"], expected)
                self.assertEqual(result["request"], report["request"])
                self.assertEqual(result["reads_completed"], reads)
                self.assertEqual(result["turns"], len(reads) + 1)
                self.assertIsNone(result["failure"])

    def test_snapshots_include_only_mandatory_fields_and_opened_details(self):
        for case, path in CASES.items():
            snapshots = []

            def choose(text):
                snapshots.append(json.loads(text))
                return scripted(text)

            result = investigate(case, "complete", choose)
            source = json.loads(path.read_bytes())
            for value in [path.name, source["request"], '"complete"', "decision", "diagnosis",
                          "status", "shared", *(e["call"] for e in source["events"] if "call" in e)]:
                self.assertNotIn(value, json.dumps(snapshots))
            full = result["observations"]
            reads = result["reads_completed"]
            for turn, seen in enumerate(snapshots):
                for n, row in enumerate(seen["events"], 1):
                    expected = full["events"][n - 1]
                    if n in reads[turn:]:
                        expected = {"event": expected["event"]}
                    self.assertEqual(row, expected)
            self.assertEqual(snapshots[-1], full)


class InvestigationTests(unittest.TestCase):
    def test_known_requests_and_specific_referrals(self):
        for case, decision in enumerate(("no_alert", "repeated_lookups", "no_alert", "slow_model"), 1):
            result = investigate(case, "complete", scripted)
            self.assertEqual(result["decision"], decision)
            self.assertEqual(result["reads_completed"], sorted(result["reads_completed"], reverse=True))
            self.assertIsNone(result["failure"])
            for view, request, cites in (
                ("incomplete", "return" if case < 3 else "interval", [[3], [7], [5], [5]]),
                ("conflict", "call_link" if case < 3 else "clock", [[3, 4], [7, 8], [5], [5]]),
            ):
                result = investigate(case, view, scripted)
                self.assertEqual(result["proposal"], proposal("review", cites[case - 1], request))
                self.assertEqual(result["decision"], "review")
                self.assertIsNone(result["failure"])
                opened = [] if request == "return" else cites[case - 1][-1:]
                self.assertEqual(result["reads_completed"], opened)

    def test_unsupported_claims_stay_visible_and_do_not_clear_the_request(self):
        repeat = proposal("repeated_lookups", [2, 4, 6, 8, 9])
        slow = proposal("slow_model", [5])
        timings = [1, 2, 3, 4, 5]
        for case, reads, claim, view in (
            (2, [8, 6], repeat, "complete"),
            (2, [2, 4, 6, 8], proposal("repeated_lookups", [6, 8, 9]), "complete"),
            (2, [2, 4, 6, 8], repeat, "conflict"),
            (2, [2, 4, 6], repeat, "incomplete"),
            (1, [2, 4], proposal("repeated_lookups", [2, 4, 5]), "complete"),
            (1, [], proposal("no_alert", [2, 4, 5]), "complete"),
            (3, timings, proposal("no_alert", timings), "incomplete"),
            (4, [], slow, "complete"),
            (4, [5], slow, "complete"),
            (4, timings, slow, "incomplete"),
            (4, timings, slow, "conflict"),
            (4, timings, proposal("slow_model", [1]), "complete"),
            (4, timings, proposal("slow_model", [5, 5]), "complete"),
            (4, timings, proposal("slow_tool", [5]), "complete"),
            (4, timings, proposal("slow_model", [5], "clock"), "complete"),
            (4, timings, proposal("no_alert", timings), "complete"),
        ):
            with self.subTest(case=case, view=view, claim=claim, reads=reads):
                result = respond(case, reads, claim, view)
                self.assertEqual(result["proposal"], claim)
                self.assertTrue(result["unsupported"])
                self.assertEqual(result["failure"], "unsupported diagnosis")
                self.assertEqual(result["decision"], "review")

    def test_referrals_must_identify_the_observed_problem(self):
        for case, reads, cites, request, view in (
            (2, [], [7], "return", "complete"),
            (2, [], [3], "return", "incomplete"),
            (2, [8], [8], "call_link", "conflict"),
            (2, [], [7, 8], "call_link", "conflict"),
            (4, [], [5], "interval", "incomplete"),
            (4, [5], [5], "clock", "incomplete"),
            (4, [5], [5], "interval", "complete"),
            (4, [5], [5], "none", "conflict"),
        ):
            claim = proposal("review", cites, request)
            result = respond(case, reads, claim, view)
            self.assertEqual(result["proposal"], claim)
            self.assertEqual(result["failure"], "invalid referral")

    def test_duplicate_foreign_and_parameterized_reads_stop_immediately(self):
        for action in ({"read": 4, "request": "untrusted"},
                       *({"read": n} for n in (2, 1, 0, 6, True, 4.0, [], "../untrusted", "restart"))):
            result = respond(1, [2], action)
            self.assertEqual(result["failure"], "denied read")
            self.assertEqual(result["reads_completed"], [2])
            self.assertEqual(result["reads_requested"], 2)
            self.assertNotIn("untrusted", json.dumps(result))

    def test_malformed_actions_and_failures_leave_no_raw_payload_or_retry(self):
        for reply in ('{"read":4}' + " " * 503, '{"read":2,"read":4}', "null", [], "untrusted",
                      json.dumps(proposal("slow_model", [True])),
                      json.dumps(proposal("review", [5], "untrusted")),
                      json.dumps(dict(proposal("slow_model", [5]), extra="untrusted")),
                      TimeoutError("untrusted"), OSError("untrusted")):
            choose = Mock(side_effect=['{"read":5}', reply])
            result = investigate(4, "complete", choose)
            self.assertEqual(result["turns"], 2)
            self.assertEqual(result["reads_completed"], [5])
            self.assertIsNone(result["proposal"])
            self.assertEqual(result["decision"], "review")
            expected = "invalid action"
            if isinstance(reply, OSError):
                expected = "timeout" if isinstance(reply, TimeoutError) else "local runtime"
            self.assertEqual(result["failure"], expected)
            self.assertNotIn("untrusted", json.dumps(result))

    def test_cli_distinguishes_unavailable_interval_from_unopened_intervals(self):
        run = subprocess.run([sys.executable, "-m", "scripts.agent.investigate", "--case", "4",
                              "--view", "incomplete", "--json"], check=True, capture_output=True)
        report = json.loads(run.stdout)
        self.assertEqual(report["investigator"], "scripted")
        result, = report["results"]
        events = result["observations"]["events"]
        self.assertTrue(all("span" not in row for row in events[:-1]))
        self.assertIsNone(events[-1]["span"])
        self.assertEqual(result["proposal"], proposal("review", [5], "interval"))
