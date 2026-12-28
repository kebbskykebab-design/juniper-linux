# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise setup-void-build with isolated, local-only Git fixtures."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/setup-void-build"
UPSTREAM = "https://github.com/void-linux/void-packages.git"


class OfflineWorktreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base / "juniper"
        self.root = self.base / "build"
        (self.project / "scripts").mkdir(parents=True)
        (self.project / "bootstrap").mkdir()
        self.script = self.project / "scripts/setup-void-build"
        shutil.copy2(SCRIPT, self.script)
        sync = self.project / "scripts/sync-packages.sh"
        sync.write_text('#!/bin/sh\nset -eu\nprintf "%s\\n" "$GIT_ALLOW_PROTOCOL:$GIT_NO_LAZY_FETCH:$GIT_TERMINAL_PROMPT" > "$1/sync-marker"\n')
        sync.chmod(0o755)
        self.source = self.base / "source"
        self.source.mkdir()
        self.env = os.environ.copy()
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                        GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                        GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
                        GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        self.git("init", "--initial-branch=master", str(self.source))
        (self.source / "fixture.txt").write_text("first\n")
        self.git("-C", str(self.source), "add", ".")
        self.git("-C", str(self.source), "commit", "-m", "first")
        self.historical_blob = self.git("-C", str(self.source), "rev-parse", "HEAD:fixture.txt")
        (self.source / "fixture.txt").write_text("second\n")
        self.git("-C", str(self.source), "commit", "-am", "second")
        self.revision = self.git("-C", str(self.source), "rev-parse", "HEAD")
        self.blob = self.git("-C", str(self.source), "rev-parse", "HEAD:fixture.txt")
        (self.project / "bootstrap/void-packages.commit").write_text(self.revision + "\n")
        self.store = self.root / "void-packages.git"
        self.tree = self.root / ("void-packages-" + self.revision)

    def git(self, *args):
        return subprocess.check_output(["git", *args], env=self.env, text=True,
                                       stderr=subprocess.DEVNULL).strip()

    def stage(self):
        self.root.mkdir()
        self.git("init", "--bare", "--initial-branch=master", str(self.store))
        shutil.copytree(self.source / ".git/objects", self.store / "objects", dirs_exist_ok=True)
        self.git("--git-dir=" + str(self.store), "update-ref", "refs/heads/master", self.revision)
        self.git("--git-dir=" + str(self.store), "config", "remote.origin.url", UPSTREAM)

    def invoke(self, *args):
        env = self.env.copy()
        if args == ("--offline",):
            # Prove the entrypoint itself overrides inherited Git permissions.
            env.update(GIT_ALLOW_PROTOCOL="file", GIT_NO_LAZY_FETCH="0",
                       GIT_TERMINAL_PROMPT="1")
        return subprocess.run([str(self.script), *args, str(self.root)], env=env,
                              text=True, capture_output=True, timeout=15)

    def test_absent_root_no_write(self):
        result = self.invoke("--offline")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.root.exists())
        self.assertIn("Offline mode requires", result.stderr)

    def test_missing_store_no_clone(self):
        self.root.mkdir()
        result = self.invoke("--offline")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.store.exists())

    def test_conflicting_flags(self):
        for args in (("--offline", "--fetch"), ("--fetch", "--offline")):
            result = self.invoke(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Usage", result.stderr)
        self.assertFalse(self.root.exists())

    def test_complete_store_and_reuse(self):
        self.stage()
        for _ in range(2):
            result = self.invoke("--offline")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(self.tree))
            self.assertEqual((self.tree / "sync-marker").read_text(), ":1:0\n")
            self.assertEqual((self.tree / "fixture.txt").read_text(), "second\n")

    def test_missing_snapshot_blob_rejected_before_worktree(self):
        self.stage()
        self.git("--git-dir=" + str(self.store), "config", "remote.origin.promisor", "true")
        (self.store / "objects" / self.blob[:2] / self.blob[2:]).unlink()
        result = self.invoke("--offline")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Pinned snapshot is incomplete", result.stderr)
        self.assertFalse(self.tree.exists())

    def test_missing_historical_blob_does_not_require_history(self):
        self.stage()
        (self.store / "objects" / self.historical_blob[:2] / self.historical_blob[2:]).unlink()
        result = self.invoke("--offline")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dirty_tracked_file_rejected(self):
        self.stage()
        self.assertEqual(self.invoke("--offline").returncode, 0)
        (self.tree / "fixture.txt").write_text("dirty\n")
        (self.tree / "sync-marker").unlink()
        result = self.invoke("--offline")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Tracked changes", result.stderr)
        self.assertFalse((self.tree / "sync-marker").exists())

    def test_default_online_unchanged_with_staged_store(self):
        self.stage()
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.tree))


if __name__ == "__main__":
    unittest.main()
