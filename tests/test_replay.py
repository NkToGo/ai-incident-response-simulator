"""Check the evidence that reaches the offline investigation page."""

import json
import re
import unittest
from unittest.mock import patch

from scripts import agent, replay, verify_incident
from scripts.agent.evidence import VIEWS, project
from scripts.agent.timing import PAIR
from scripts.agent.rules import apply_rule


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.control = json.loads(verify_incident.CONTROL.read_bytes())
        self.first = json.loads(verify_incident.EXAMPLE.read_bytes())
        self.second = json.loads(verify_incident.PAYMENT.read_bytes())

    def test_build_keeps_every_record_once_without_inventing_timing(self):
        page = replay.build()
        data = re.search(r'<script type="application/json" id="recordings">(.*?)</script>', page)
        views = json.loads(data[1])
        self.assertEqual(len(views), 3)
        for case, source in zip(views, [self.first, self.second, self.control]):
            full = case["full"]
            self.assertEqual(full["trace"], source["receipt"]["trace"])
            rows = full["records"]
            self.assertIn(full["selected"], rows)
            expected = [*source["spans"], source["receipt"], source["log"], *source.get("payment_logs", [])]
            expected.extend(source[k] for k in ("dial", "metric", "counter") if k in source)
            self.assertCountEqual([row["data"] for row in rows.values()], expected)
            self.assertEqual([r["data"] for r in rows.values() if r["kind"].endswith("span")],
                             source["spans"])
        self.assertNotIn("trace", views[2]["full"]["records"]["metric"]["data"])
        self.assertNotIn("server", views[0]["full"]["records"])
        self.assertNotIn("charged", views[1]["full"]["records"]["handler"]["data"])
        self.assertNotRegex(page, r"paymentUnreachable|paymentFailure|defaultVariant|demo\.flagd")
        self.assertNotRegex(page, r'<script[^>]+src=|<link |@import|/\* (styles|code|recordings) \*/')

    def test_same_alert_projection_for_different_traces(self):
        a, b, control = replay.recordings([self.first, self.second], self.control)
        self.assertEqual(a["alert"], b["alert"])
        self.assertEqual(a["alert"]["finding"], "Review required")
        self.assertEqual(list(a["alert"]["records"]), ["log"])
        self.assertEqual(a["alert"]["records"]["log"]["data"],
                         {"event": "failed to charge card", "server.address": "payment:50051"})
        self.assertNotIn("alert", control)
        for hidden in ("Invalid token", "badAddress", a["full"]["trace"], b["full"]["trace"]):
            self.assertNotIn(hidden, json.dumps(a["alert"]))

    def test_findings_follow_evidence_when_order_and_destination_change(self):
        self.first["dial"]["target"] = "elsewhere:8443"
        self.first["spans"][1]["lookup_failed"] = "elsewhere"
        b, a, control = replay.recordings([self.second, self.first], self.control)
        self.assertEqual(b["full"]["finding"], "Check payment handling")
        self.assertIn("elsewhere:8443", a["full"]["summary"])
        self.assertNotIn("badAddress", json.dumps(a))
        self.assertEqual(control["full"]["finding"], "Healthy checkout")

    def test_invalid_or_mixed_evidence_cannot_be_published(self):
        for row, changes in (
            (self.first, {"dial": None}),
            (self.second, {"payment_logs": []}),
            (self.second["payment_logs"][0], {"trace": self.first["receipt"]["trace"]}),
            (self.second["spans"][3], {"charged": True}),
            (self.control["spans"][3], {"synthetic": None}),
        ):
            with self.subTest(changes=changes), patch.dict(row, changes), self.assertRaises(ValueError):
                replay.recordings([self.first, self.second], self.control)
        with self.assertRaises(ValueError):
            replay.recordings([self.first, self.first], self.control)


class AgentReplayTests(unittest.TestCase):
    def test_packed_events_and_findings_match_each_visible_prefix(self):
        page = replay.build()
        data = re.search(r'<script type="application/json" id="agent-recordings">(.*?)</script>', page)
        packaged = json.loads(data[1])
        self.assertEqual(packaged["names"], agent.NAMES)
        self.assertEqual(len(packaged["requests"]), 2)
        for request, path in zip(packaged["requests"], (agent.EXAMPLE, agent.SECOND)):
            original = json.loads(path.read_bytes())
            findings = request.pop("findings")
            self.assertEqual(request, original)
            observations = project(original, "complete")
            for stop in (3, 5, 7, 9):
                visible = observations["events"][:stop]
                finding = findings[str(len(visible))]
                result = apply_rule({**observations, "events": visible})
                self.assertIsNone(result["failure"])
                self.assertEqual(finding, result["finding"])
                self.assertTrue(all(1 <= n <= len(visible) for n in finding["cite"]))
                if visible[-1]["event"] == "requested":
                    self.assertEqual((finding["decision"], finding["request"]), ("review", "return"))

    def test_build_rejects_an_unpinned_shop_request(self):
        with patch.object(agent, "SECOND", agent.EXAMPLE):
            with self.assertRaisesRegex(ValueError, "distinct requests"):
                replay.build()
        with patch.dict(replay.RECORDINGS, {agent.SECOND: replay.RECORDINGS[agent.EXAMPLE]}):
            with self.assertRaisesRegex(ValueError, "pinned copy"):
                replay.build()

    def test_rejects_unrelated_events_and_blocked_findings(self):
        original = json.loads(agent.EXAMPLE.read_bytes())
        original["events"][1]["request"] = json.loads(agent.SECOND.read_bytes())["request"]
        with patch.object(replay, "read_recording", return_value=original):
            with self.assertRaisesRegex(ValueError, "unrelated request"):
                replay.build()
        with patch.object(replay, "apply_rule", return_value={"failure": "unsupported diagnosis"}):
            with self.assertRaisesRegex(ValueError, "shop agent evidence"):
                replay.build()


class TimingReplayTests(unittest.TestCase):
    def test_packed_intervals_and_findings_match_the_selected_evidence(self):
        data = re.search(r'<script type="application/json" id="agent-recordings">(.*?)</script>', replay.build())
        packaged = json.loads(data[1])
        self.assertEqual(len({r["request"] for r in packaged["requests"] + packaged["timing"]}), 4)
        for request, path in zip(packaged["timing"], PAIR, strict=True):
            original = json.loads(path.read_bytes())
            views = request.pop("views")
            self.assertEqual(set(views), set(VIEWS))
            self.assertEqual(request["elapsed_us"], original["elapsed_us"])
            self.assertEqual(request["request"], original["request"])
            self.assertEqual(request["products"], original["products"])
            for event, row in zip(request["events"], original["events"], strict=True):
                self.assertEqual(event, {key: value for key, value in row.items() if key != "span"})
            for mode, view in views.items():
                visible = project(original, mode)
                self.assertEqual(view["spans"], [row.get("span") for row in visible["events"]])
                self.assertEqual(view["finding"], apply_rule(visible)["finding"])
            self.assertIsNone(views["incomplete"]["spans"][-1])
            self.assertGreater(views["conflict"]["spans"][-1]["end_us"], request["elapsed_us"])
            for mode, evidence in (("incomplete", "interval"), ("conflict", "clock")):
                finding = views[mode]["finding"]
                self.assertEqual((finding["decision"], finding["request"], finding["cite"]),
                                 ("review", evidence, [5]))

    def test_build_rejects_duplicate_unpinned_or_invalid_timing_sources(self):
        with patch.object(replay, "PAIR", (PAIR[0], PAIR[0])):
            with self.assertRaisesRegex(ValueError, "distinct requests"):
                replay.build()
        with patch.dict(replay.RECORDINGS, {PAIR[1]: replay.RECORDINGS[PAIR[0]]}):
            with self.assertRaisesRegex(ValueError, "pinned copy"):
                replay.build()
        original = json.loads(PAIR[1].read_bytes())
        original["events"][-1]["span"]["start_us"] = 0
        with patch.object(replay, "read_recording", return_value=original):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                replay.timed_request(PAIR[1])

    def test_timing_rule_must_release_the_finding(self):
        blocked = {"failure": None, "decision": "review", "finding": {"decision": "slow_model"}}
        with patch.object(replay, "apply_rule", return_value=blocked):
            with self.assertRaisesRegex(ValueError, "shop agent evidence"):
                replay.timed_request(PAIR[1])
