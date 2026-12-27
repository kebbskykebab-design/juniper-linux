#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline rejection tests with synthetic metadata and empty lockfiles."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SeedDeltaRejections(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        source = self.root / "bootstrap"
        source.mkdir()
        for name in ("fetch.py", "verify-seed-delta.py"):
            shutil.copyfile(ROOT / "bootstrap" / name, source / name)
        for name in ("x86_64.sha256", "xfce-x86_64.sha256"):
            (source / name).write_text("")
        constants = runpy.run_path(str(source / "fetch.py"))
        self.manifest = {
            "schema": 1,
            "static_xbps_sha256": constants["TOOLS_HASH"],
            "void_xbps_fingerprint": constants["KEY"].removesuffix(".plist"),
            "packages": [{"synthetic": True}],
        }
        self.script = source / "verify-seed-delta.py"
        self.output = self.root / "output"

    def reject(self, expected):
        manifest = self.root / "fixture.json"
        manifest.write_text(json.dumps(self.manifest))
        result = subprocess.run([sys.executable, "-B", self.script, self.root,
                                 manifest, self.output], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(expected, result.stderr)
        self.assertFalse(self.output.exists())

    def test_invalid_authority(self):
        self.manifest["void_xbps_fingerprint"] = "00"
        self.reject("does not match the pinned Void authority")

    def test_empty_delta(self):
        self.manifest["packages"] = []
        self.reject("empty or invalid seed delta")

    def test_missing_archive(self):
        self.reject("expected regular file: xbps-static")


if __name__ == "__main__":
    unittest.main()
