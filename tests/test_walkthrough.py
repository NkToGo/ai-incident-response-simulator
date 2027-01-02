"""Verify the evidence and shared components behind the three guided incidents."""

import csv
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import agent, replay, verify_comparison, verify_incident, walkthrough


class WalkthroughTests(unittest.TestCase):
    def test_self_contained_order_and_recorded_proposal(self):
        page = walkthrough.build()
        data = json.loads(re.search(r'<script type="application/json" id="evidence">(.*?)</script>', page)[1])
        order = json.loads(verify_incident.EXAMPLE.read_bytes())
        expected = replay.full_view(order)
        self.assertEqual(data["view"]["trace"], expected["trace"])
        self.assertEqual(data["view"]["records"], {
            key: {"data": expected["records"][key]["data"]}
            for key in ("order", "dial", "call", "receipt", "log")
        })
        self.assertEqual(data["proposal"], {"decision": "routing", "cite": ["checkout", "dial"], "request": "dial"})
        self.assertEqual(set(data), {"view", "proposal"})
        self.assertNotRegex(page, r'<script[^>]+src=|<link |@import|/\* (styles|code|evidence) \*/')
        self.assertNotRegex(page, r'localStorage|sessionStorage|fetch\(|paymentUnreachable|paymentFailure')
        self.assertIn("default-src 'none'", page)
        for script in ("verification.js", "routing.js"):
            self.assertIn((replay.HERE / script).read_text(encoding="utf-8"), page)

    def test_agent_cases_include_pinned_observations_without_console_answers(self):
        page = walkthrough.build()
        data = json.loads(re.search(r'<script type="application/json" id="agent-recordings">(.*?)</script>', page)[1])
        self.assertEqual(data["names"], agent.NAMES)
        self.assertEqual(data["requests"], [json.loads(p.read_bytes()) for p in (agent.EXAMPLE, agent.SECOND)])
        for request, path in zip(data["timing"], replay.PAIR, strict=True):
            spans = request.pop("views")["complete"]["spans"]
            for event, span in zip(request["events"], spans, strict=True):
                event["span"] = span
            self.assertEqual(request, json.loads(path.read_bytes()))
        self.assertNotRegex(page, r'"findings?"|/\* agent recordings \*/|<!-- practice -->')
        console = replay.build()
        for asset in ("theme.css", "practice.css", "practice.html", "practice.js"):
            source = (replay.HERE / asset).read_text(encoding="utf-8")
            for output in (page, console):
                self.assertEqual(output.count(source), 1)

    def test_rejects_reversed_or_unpinned_practice_cases(self):
        for build in (replay.build, walkthrough.build):
            with patch.object(replay, "PAIR", replay.PAIR[::-1]), self.assertRaisesRegex(ValueError, "incident order"):
                build()
            with patch.dict(replay.RECORDINGS, {agent.SECOND: replay.RECORDINGS[agent.EXAMPLE]}):
                with self.assertRaisesRegex(ValueError, "pinned copy"):
                    build()

    def test_unpinned_order_cannot_replace_the_walkthrough(self):
        with patch.dict(walkthrough.RECORDINGS, {1: (verify_incident.PAYMENT, walkthrough.RECORDINGS[1][1])}):
            with self.assertRaisesRegex(ValueError, "pinned copy"):
                walkthrough.build()

    def test_rejects_mixed_missing_and_inaccurate_model_records(self):
        with verify_comparison.OUTCOMES.open(encoding="utf-8", newline="") as stream:
            row = next(item for item in csv.DictReader(stream) if item["method"] == "local")
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "outcomes.csv"
            for rows in ([], [row, row], [dict(row, order="2")], [dict(row, input_sha256="")],
                         [dict(row, cited="checkout")], [dict(row, decision="routing")]):
                with self.subTest(rows=rows), patch.object(verify_comparison, "OUTCOMES", source):
                    with source.open("w", encoding="utf-8", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=row)
                        writer.writeheader()
                        writer.writerows(rows)
                    with self.assertRaises(ValueError):
                        walkthrough.build()
