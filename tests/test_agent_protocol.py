"""Check disclosure and drift using public development views only."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.agent import verify_protocol as protocol
from scripts.agent.investigate import load_request
from scripts.agent.verify_scoring import examples


def write_part(path, record):
    data = json.dumps(record).encode() + b"\n"
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class PublicProtocolTests(unittest.TestCase):
    def test_public_check_needs_no_reserved_files_or_execution(self):
        with patch.object(protocol, "read_pair", side_effect=AssertionError), \
                patch("subprocess.run", side_effect=AssertionError):
            manifest = protocol.verify_public()
        self.assertEqual(len(manifest["pairs"]), 10)
        self.assertEqual(manifest["methods"], ["rules", "local"])
        self.assertEqual(manifest["limits"]["retries"], 0)
        self.assertEqual(manifest["limits"]["turns"], 5 * 5 + 5 * 6)
        self.assertEqual(manifest["limits"]["generated_tokens"], 55 * 96)
        for row in manifest["pairs"]:
            self.assertEqual(row.keys(), {"pair", "input_sha256", "reference_sha256"})

    def test_reordering_the_manifest_breaks_the_pin(self):
        data = json.loads(protocol.MANIFEST.read_bytes())
        data["pairs"].reverse()
        with patch.object(Path, "read_bytes", return_value=json.dumps(data).encode()), \
                self.assertRaises(ValueError):
            protocol.verify_public()

    def test_method_drift_breaks_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "method.py"
            path.write_bytes(b"same\r\n")
            pin = hashlib.sha256(b"same\n").hexdigest()
            protocol.check_file(path, pin)
            path.write_bytes(b"changed\n")
            with self.assertRaises(ValueError):
                protocol.check_file(path, pin)

    def test_cli_distinguishes_public_checks_and_hides_bad_file_contents(self):
        command = [sys.executable, "-m", "scripts.agent.verify_protocol"]
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertIn("Reserved files were not checked", result.stdout)
        self.assertIn("No investigations or model calls", result.stdout)
        with tempfile.TemporaryDirectory() as temp:
            invalid = subprocess.run([*command, "--bundle", temp], capture_output=True, text=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertNotIn(temp, invalid.stderr)
            self.assertFalse(invalid.stdout)


class BundleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.inputs = self.root / "inputs"
        self.keys = self.root / "references"
        self.inputs.mkdir()
        self.keys.mkdir()
        rows = []
        # Exercise the file layout with five existing views of each task.
        fixtures = sorted(examples(), key=lambda row: row[0] > 2)
        for pair, (case, view, key) in enumerate(fixtures[:5] + fixtures[6:11], 1):
            _, observations = load_request(case, view)
            name = f"{pair:02}.json"
            source = {"pair": pair, "nonce": f"{pair:032x}", "request": f"{pair:012x}",
                      "observations": observations}
            reference = {"pair": pair, "nonce": f"{pair + 10:032x}", "reference": key}
            rows.append({"pair": pair, "input_sha256": write_part(self.inputs / name, source),
                         "reference_sha256": write_part(self.keys / name, reference)})
        self.manifest = {"pairs": rows}

    def test_files_are_checked_without_running_either_method(self):
        with patch.object(protocol, "development_inputs", return_value=set()), \
                patch("scripts.agent.rules.check_snapshot", side_effect=AssertionError), \
                patch("scripts.agent.investigate.investigate_snapshot", side_effect=AssertionError):
            protocol.verify_bundle(self.root, self.manifest)
        _, observations, reference = protocol.read_pair(self.root, self.manifest["pairs"][0])
        self.assertEqual(observations, load_request(1, "complete")[1])
        self.assertEqual(reference["cite"], [2, 4, 5])

    def test_development_views_remain_excluded_with_new_identifiers_and_nonces(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            protocol.verify_bundle(self.root, self.manifest)

    def test_duplicate_evidence_ignores_file_metadata_and_key_order(self):
        left = json.loads((self.inputs / "02.json").read_bytes())
        right = json.loads((self.inputs / "01.json").read_bytes())
        right["observations"] = dict(reversed(list(left["observations"].items())))
        self.manifest["pairs"][0]["input_sha256"] = write_part(self.inputs / "01.json", right)
        with patch.object(protocol, "development_inputs", return_value=set()), \
                self.assertRaisesRegex(ValueError, "Duplicate"):
            protocol.verify_bundle(self.root, self.manifest)

    def test_reference_cannot_cite_an_event_outside_its_request(self):
        path = self.keys / "01.json"
        data = json.loads(path.read_bytes())
        data["reference"]["cite"] = [9]
        row = self.manifest["pairs"][0]
        row["reference_sha256"] = write_part(path, data)
        with self.assertRaisesRegex(ValueError, "Invalid reference"):
            protocol.read_pair(self.root, row)

    def test_replacement_of_either_file_is_detected_before_use(self):
        for directory in (self.inputs, self.keys):
            path = directory / "01.json"
            original = path.read_bytes()
            path.write_bytes((directory / "02.json").read_bytes())
            with self.assertRaises(ValueError):
                protocol.read_pair(self.root, self.manifest["pairs"][0])
            path.write_bytes(original)

    def test_extra_or_missing_files_are_rejected(self):
        extra = self.inputs / "11.json"
        extra.touch()
        with self.assertRaises(ValueError):
            protocol.verify_bundle(self.root, self.manifest)
        extra.unlink()
        (self.keys / "10.json").unlink()
        with self.assertRaises(ValueError):
            protocol.verify_bundle(self.root, self.manifest)
