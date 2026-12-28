# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic entry-point tests; no real Void package, download or build."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1] / "scripts/bootstrap-void-build"


class OfflineBootstrap(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.scripts = self.project / "scripts"
        self.bootstrap = self.project / "bootstrap"
        self.cache = self.root / "cache with spaces"
        self.tree = self.root / "work tree"
        self.repo = self.tree / "hostdir/binpkgs/juniper-bootstrap"
        self.bin = self.root / "bin"
        self.log = self.root / "events.jsonl"
        for directory in (self.scripts, self.bootstrap, self.cache / "packages",
                          self.tree, self.bin):
            directory.mkdir(parents=True)
        self.name = "test-1.0_1.x86_64.xbps"
        self.data = b"synthetic archive"
        self.archive = self.cache / "packages" / self.name
        self.archive.write_bytes(self.data)
        (self.bootstrap / "build-root-x86_64.sha256").write_text(
            hashlib.sha256(self.data).hexdigest() + "  bootstrap/" + self.name + "\n")
        shutil.copy2(ENTRY, self.scripts / ENTRY.name)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        EVENTS=str(self.log), TREE=str(self.tree), CACHE=str(self.cache),
                        NAME=self.name, REPO=str(self.repo), REAL_CP=shutil.which("cp"))
        preamble = '''#!/usr/bin/env python3
import json, os, pathlib, sys
with open(os.environ["EVENTS"], "a") as out:
    out.write(json.dumps([pathlib.Path(sys.argv[0]).name, *sys.argv[1:]]) + "\\n")
'''
        self.stub(self.bootstrap / "fetch.py", preamble + '''
if os.environ.get("VERIFY_FAIL"):
    sys.exit(9)
if pathlib.Path(sys.argv[1]).is_symlink():
    sys.exit(10)
if os.environ.get("MUTATE_AFTER_VERIFY"):
    (pathlib.Path(sys.argv[1]) / "packages" / os.environ["NAME"]).write_bytes(b"bad")
''')
        self.stub(self.scripts / "setup-void-build", preamble +
                  'print(os.environ["TREE"])\n')
        self.stub(self.bin / "xbps-rindex", preamble)
        self.stub(self.tree / "xbps-src", preamble)
        self.stub(self.bin / "cp", preamble + '''
import subprocess
subprocess.run([os.environ["REAL_CP"], *sys.argv[1:]], check=True)
if os.environ.get("CORRUPT_COPY"):
    pathlib.Path(sys.argv[-1]).write_bytes(b"changed")
''')

    def stub(self, path, text):
        path.write_text(text)
        path.chmod(0o755)

    def invoke(self, *args, **env):
        return subprocess.run([self.scripts / ENTRY.name, *args],
                              env=dict(self.env, **env), text=True, capture_output=True,
                              timeout=15)

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def names(self):
        return [event[0] for event in self.events()]

    def test_offline_success(self):
        result = self.invoke("--offline", self.cache, self.root / "build root")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events()[:2], [
            ["fetch.py", str(self.cache), "--build-root", "--verify-only"],
            ["setup-void-build", "--offline", str(self.root / "build root")]])
        self.assertEqual(self.names(), ["fetch.py", "setup-void-build", "cp", "xbps-rindex", "xbps-src"])
        self.assertEqual((self.repo / self.name).read_bytes(), self.data)
        self.assertEqual(self.events()[-1], ["xbps-src", "-A", "x86_64", "-N", "-r", "juniper-bootstrap", "binary-bootstrap"])

    def test_offline_default_root(self):
        self.assertEqual(self.invoke("--offline", self.cache).returncode, 0)
        self.assertEqual(self.events()[1], ["setup-void-build", "--offline"])

    def test_signature_verifier_failure_before_setup(self):
        self.assertNotEqual(self.invoke("--offline", self.cache, VERIFY_FAIL="1").returncode, 0)
        self.assertEqual(self.names(), ["fetch.py"])
        self.assertFalse(self.repo.exists())

    def test_no_canonicalization_before_verifier(self):
        linked = self.root / "linked"
        linked.symlink_to(self.cache, target_is_directory=True)
        self.assertNotEqual(self.invoke("--offline", linked).returncode, 0)
        self.assertEqual(self.events(), [["fetch.py", str(linked), "--build-root", "--verify-only"]])

    def test_tampering_after_verification_before_setup(self):
        self.assertNotEqual(self.invoke("--offline", self.cache, MUTATE_AFTER_VERIFY="1").returncode, 0)
        self.assertEqual(self.names(), ["fetch.py"])

    def test_copied_bytes_checked_before_index(self):
        self.assertNotEqual(self.invoke("--offline", self.cache, CORRUPT_COPY="1").returncode, 0)
        self.assertEqual(self.names(), ["fetch.py", "setup-void-build", "cp"])

    def test_repository_symlink_rejected(self):
        extra = self.root / "other"
        extra.mkdir()
        (self.tree / "hostdir").symlink_to(extra, target_is_directory=True)
        self.assertNotEqual(self.invoke("--offline", self.cache).returncode, 0)
        self.assertEqual(self.names(), ["fetch.py", "setup-void-build"])
        self.assertEqual(list(extra.iterdir()), [])

    def test_existing_unlocked_archive_rejected(self):
        self.repo.mkdir(parents=True)
        (self.repo / "unexpected.xbps").write_bytes(b"unexpected")
        self.assertNotEqual(self.invoke("--offline", self.cache).returncode, 0)
        self.assertEqual(self.names(), ["fetch.py", "setup-void-build"])

    def test_online_unchanged(self):
        result = self.invoke(self.cache, self.root / "build root", VERIFY_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events()[0], ["setup-void-build", str(self.root / "build root")])
        self.assertEqual(self.names(), ["setup-void-build", "cp", "xbps-rindex", "xbps-src"])

    def test_invalid_args(self):
        self.assertEqual(self.invoke("--offline").returncode, 2)
        self.assertEqual(self.events(), [])


if __name__ == "__main__":
    unittest.main()
