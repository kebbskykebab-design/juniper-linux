#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the package inventory using synthetic data, offline."""
import json
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/release-inventory.py"

class InventoryTest(unittest.TestCase):
    def test_synthetic_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "database.plist"
            data = {"_XBPS_ALTERNATIVES_": {}, "example": {
                "architecture": "x86_64", "pkgver": "example-1_1",
                "license": "MIT", "sourcepkg": "example-1_1"}}
            path.write_bytes(plistlib.dumps(data))
            result = subprocess.run([sys.executable, "-B", SCRIPT, "--pkgdb", path],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout), [{"name": "example", "architecture": "x86_64",
                "package": "example-1_1", "license_metadata": "MIT",
                "source_package": "example-1_1", "source_revisions": None}])

    def test_missing_database_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-B", SCRIPT, "--pkgdb", Path(tmp) / "missing"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected a regular package database file", result.stderr)

if __name__ == "__main__":
    unittest.main()
