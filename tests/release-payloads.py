#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the release package comparison with small, disposable inputs."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


script = Path(__file__).resolve().parents[1] / "scripts/compare-release-payloads.py"


class ComparePayloads(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.seed = Path(workspace) / "seed"
        self.juniper = Path(workspace) / "juniper"
        self.upgrade = Path(workspace) / "upgrade"
        for directory in (self.seed, self.juniper, self.upgrade):
            directory.mkdir()
        (self.seed / "base.xbps").write_bytes(b"base")
        (self.juniper / "desktop.xbps").write_bytes(b"desktop")
        (self.upgrade / "base.xbps").write_bytes(b"base")
        (self.upgrade / "desktop.xbps").write_bytes(b"desktop")
        (self.upgrade / "base.xbps.sig2").write_bytes(b"not compared")

    def run_comparison(self, *paths):
        return subprocess.run([sys.executable, "-B", script, *paths],
                              capture_output=True, text=True, check=False)

    def test_combined_installer_matches_upgrade(self):
        result = self.run_comparison(self.seed, self.juniper, self.upgrade)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["identical_count"], 2)

    def test_reports_missing_unexpected_and_changed(self):
        (self.upgrade / "base.xbps").write_bytes(b"different")
        (self.upgrade / "desktop.xbps").unlink()
        (self.upgrade / "extra.xbps").touch()
        result = self.run_comparison(self.seed, self.juniper, self.upgrade)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing_from_upgrade"], ["desktop.xbps"])
        self.assertEqual(report["unexpected_in_upgrade"], ["extra.xbps"])
        self.assertEqual(report["changed"], {"base.xbps": {
            "installer_sha256": hashlib.sha256(b"base").hexdigest(),
            "upgrade_sha256": hashlib.sha256(b"different").hexdigest()}})

    def test_rejects_duplicate_names_and_directories(self):
        (self.juniper / "base.xbps").write_bytes(b"base")
        result = self.run_comparison(self.seed, self.juniper, self.upgrade)
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate installer archive names", result.stderr)
        result = self.run_comparison(self.seed, self.seed)
        self.assertEqual(result.returncode, 2)
        self.assertIn("package directories must be distinct", result.stderr)

    def test_rejects_symlink_and_empty_payload(self):
        (self.juniper / "desktop.xbps").unlink()
        (self.juniper / "desktop.xbps").symlink_to(self.upgrade / "desktop.xbps")
        result = self.run_comparison(self.seed, self.juniper, self.upgrade)
        self.assertEqual(result.returncode, 2)
        self.assertIn("expected a regular package file", result.stderr)
        (self.juniper / "desktop.xbps").unlink()
        result = self.run_comparison(self.seed, self.juniper, self.upgrade)
        self.assertEqual(result.returncode, 2)
        self.assertIn("no XBPS packages", result.stderr)


if __name__ == "__main__":
    unittest.main()
