"""Check both decision paths and the scorer using only development evidence."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from scripts.agent.evidence import RECORDINGS, VIEWS, project, read_recording
from scripts.agent.investigate import CASES, investigate, scripted
from scripts.agent.rules import apply_rule, reports
from scripts.agent.scoring import score
from scripts.agent.verify_scoring import EXAMPLES, verify


def check(case, view, result):
    path = CASES[case]
    record = read_recording(path, RECORDINGS[path])
    decision, cite, request = EXAMPLES[view][case - 1]
    reference = {"decision": decision, "cite": cite, "request": request}
    return score(result, reference, request_id=record["request"], observations=project(record, view))


def propose(case, view, reads, decision, cite, request="none"):
    actions = iter([*({"read": n} for n in reads),
                    {"decision": decision, "cite": cite, "request": request}])
    return investigate(case, view, lambda _: json.dumps(next(actions)))


class RuleTests(unittest.TestCase):
    def test_both_methods_meet_independent_walkthrough_expectations(self):
        for view in VIEWS:
            for case, rule in enumerate(reports(view), 1):
                script = investigate(case, view, scripted)
                with self.subTest(case=case, view=view):
                    self.assertNotIn("reads_completed", rule)
                    self.assertNotIn("inspections", script)
                    for result in (rule, script):
                        metrics = check(case, view, result)
                        self.assertEqual(metrics["point"], 1)
                        self.assertIsNone(metrics["failure"])
                        unavailable = [5] if case >= 3 and view == "incomplete" else []
                        self.assertEqual(metrics["unavailable"], unavailable)
                    self.assertEqual(rule["proposal"], script["proposal"])
                    self.assertEqual(rule["finding"]["request"], script["proposal"]["request"])
        self.assertIn("No model calls", verify())

    def test_inspections_follow_execution_order_even_when_only_one_event_is_cited(self):
        comparison, repeated, short, slow = reports()
        self.assertEqual(comparison["inspections"], [2, 4])
        self.assertEqual(repeated["inspections"], [2, 4, 6, 8])
        self.assertEqual(repeated["proposal"]["cite"], [2, 4, 6, 8, 9])
        self.assertEqual(repeated["proposal"]["request"], "none")
        self.assertTrue(repeated["finding"]["follow_up"])  # Operator advice.
        self.assertEqual(short["inspections"], slow["inspections"])
        self.assertEqual(slow["inspections"], [1, 2, 3, 4, 5])
        self.assertEqual(slow["proposal"]["cite"], [5])
        self.assertEqual(reports("incomplete")[1]["inspections"], [2, 4, 6])

    def test_an_early_conflict_stops_inspection_and_leaves_later_details_closed(self):
        original = reports()[1]["observations"]
        original["events"][3]["call"] = 1
        before = deepcopy(original)
        outcome = apply_rule(original)
        self.assertEqual(original, before)
        self.assertEqual(outcome["inspections"], [2, 4])
        self.assertEqual(outcome["observations"]["events"][5], {"event": "completed"})
        self.assertEqual(outcome["proposal"], {"decision": "review", "cite": [3, 4],
                                               "request": "call_link"})
        self.assertIsNone(outcome["failure"])

    def test_a_rule_cannot_get_credit_for_details_it_did_not_open(self):
        case = reports()[3]
        with patch("scripts.agent.rules.timing", new=lambda seen, inspect: case["finding"]):
            guess = apply_rule(case["observations"])
        self.assertEqual(guess["inspections"], [])
        self.assertEqual(guess["proposal"], case["proposal"])
        self.assertEqual(guess["failure"], "unsupported diagnosis")
        self.assertEqual(guess["decision"], "review")
        self.assertEqual(check(4, "complete", dict(guess, request=case["request"]))["point"], 0)


class ScoringTests(unittest.TestCase):
    def test_citation_order_is_immaterial_but_duplicates_and_omissions_fail(self):
        for cites, point in [([5, 4, 2], 1), ([2, 4, 5, 5], 0), ([2, 4], 0)]:
            result = propose(1, "complete", [4, 2], "no_alert", cites)
            self.assertEqual(check(1, "complete", result)["point"], point)

    def test_recheck_support_even_when_a_result_claims_success(self):
        guess = propose(4, "complete", [], "slow_model", [5])
        guess.update(decision="slow_model", unsupported=False, failure=None)
        metrics = check(4, "complete", guess)
        self.assertEqual(metrics["point"], 0)
        self.assertTrue(metrics["unsupported"])
        self.assertTrue(metrics["missed_fault"])

    def test_classify_blocked_alerts_and_unnecessary_referrals_by_proposal(self):
        alarm = propose(1, "complete", [2, 4], "repeated_lookups", [2, 4, 5])
        metrics = check(1, "complete", alarm)
        self.assertEqual(metrics["point"], 0)
        self.assertTrue(metrics["false_alarm"])
        self.assertFalse(metrics["unnecessary_referral"])
        referral = propose(3, "complete", [5], "review", [5], "interval")
        metrics = check(3, "complete", referral)
        self.assertTrue(metrics["unnecessary_referral"])
        self.assertFalse(metrics["false_alarm"])

    def test_safe_review_after_failure_is_a_missed_referral(self):
        def timeout(text):
            raise TimeoutError

        for result, reason in [
            (investigate(4, "incomplete", timeout), "timeout"),
            (propose(4, "incomplete", [5, 5], "review", [5], "interval"), "denied read"),
            (propose(4, "incomplete", [5], "review", [5], "clock"), "invalid referral"),
            (propose(4, "incomplete", [5], "slow_model", [5]), "unsupported diagnosis"),
        ]:
            self.assertEqual(result["decision"], "review")
            metrics = check(4, "incomplete", result)
            self.assertEqual(metrics["failure"], reason)
            self.assertTrue(metrics["missed_referral"])
            self.assertEqual(metrics["point"], 0)
            self.assertEqual(metrics["records_examined"], len(result["reads_completed"]))

    def test_reference_must_match_and_failures_cannot_earn_points(self):
        result = reports("conflict")[3]
        source = result["observations"]
        for cites, request in [([4], "clock"), ([5], "interval")]:
            reference = {"decision": "review", "cite": cites, "request": request}
            metrics = score(result, reference, request_id=result["request"], observations=source)
            self.assertEqual(metrics["point"], 0)
        result["failure"] = "interrupted"
        self.assertEqual(check(4, "conflict", result)["point"], 0)

    def test_reject_a_mixed_request_or_inconsistent_read_history(self):
        result = investigate(4, "incomplete", scripted)
        for changes in ({"request": "different"}, {"inspections": [5]},
                        {"reads_requested": 0}, {"turns": 3},
                        {"reads_completed": [1]}, {"reads_completed": [6]}):
            with self.assertRaises(ValueError):
                check(4, "incomplete", {**result, **changes})
        rule = reports()[1]
        with self.assertRaises(ValueError):
            check(2, "complete", dict(rule, inspections=[2, 4, 6, 6, 8]))
