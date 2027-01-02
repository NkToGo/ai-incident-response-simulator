"""Verify the standalone page uses one checked order and a recorded proposal."""

import csv
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import replay, verify_comparison, verify_incident, walkthrough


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
