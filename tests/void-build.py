# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise managed Void worktrees against a temporary Git upstream."""
import hashlib
import os
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
UPSTREAM_URL = "https://github.com/void-linux/void-packages.git"


class VoidBuildTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "juniper-base"
        self.upstream = self.root / "upstream"
        self.build = self.project / ".juniper-build"
        self.store = self.build / "void-packages.git"
        self.script = self.project / "scripts/setup-void-build"
        self.pin = self.project / "bootstrap/void-packages.commit"
        self.script.parent.mkdir(parents=True)
        self.pin.parent.mkdir()
        for script in ("setup-void-build", "bootstrap-void-build", "sync-packages.sh"):
            shutil.copy2(PROJECT / "scripts" / script, self.script.parent)
        for source in ("packages/base", "rootfs", "LICENSES"):
            shutil.copytree(PROJECT / source, self.project / source)
        # These tests check isolated source staging, not actual package contents.
        # Fill ONLY intentionally omitted upstream inputs with synthetic fixtures.
        manifest_bytes = (PROJECT / "bootstrap/void-base-files-stage.json").read_bytes()
        self.assertEqual(hashlib.sha256(manifest_bytes).hexdigest(),
                         "6bfdc4354368b8b421fcd723ea9534d6d3b5ae35d25374b1f2cb3da40bd20151")
        for entry in json.loads(manifest_bytes)["files"]:
            relative = Path(entry["target"])
            self.assertFalse(relative.is_absolute() or ".." in relative.parts)
            self.assertTrue(relative.is_relative_to("packages/base/juniper-base-files/files"))
            fixture = self.project / relative
            if not fixture.exists():
                fixture.parent.mkdir(parents=True, exist_ok=True)
                fixture.write_text("synthetic omitted upstream file for staging test\n")

        self.env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
        self.env["GIT_CONFIG_KEY_0"] = f"url.{self.upstream.as_uri()}.insteadOf"
        self.env["GIT_CONFIG_VALUE_0"] = UPSTREAM_URL
        self.upstream.mkdir()
        self.git(self.upstream, "init", "-q", "-b", "master")
        self.git(self.upstream, "config", "user.name", "Build Test")
        self.git(self.upstream, "config", "user.email", "build-test@example.invalid")
        self.git(self.upstream, "config", "uploadpack.allowFilter", "true")
        xbps_src = self.upstream / "xbps-src"
        xbps_src.write_text("#!/bin/sh\n")
        xbps_src.chmod(0o755)
        self.upstream_template = Path("srcpkgs/example/template")
        (self.upstream / self.upstream_template).parent.mkdir(parents=True)
        self.first = self.commit("first upstream recipe\n")
        self.revision = self.commit("pinned upstream recipe\n")
        self.pin.write_text(f"{self.revision}\n")
        self.tree = self.build / f"void-packages-{self.revision}"

    def git(self, directory, *args):
        return subprocess.run(["git", "-C", directory, *args], check=True, env=self.env,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, content):
        (self.upstream / self.upstream_template).write_text(content)
        self.git(self.upstream, "add", "--all")
        self.git(self.upstream, "commit", "-qm", content.strip())
        return self.git(self.upstream, "rev-parse", "HEAD")

    def setup(self, *args, success=True):
        run = subprocess.run([self.script, *args], env=self.env, capture_output=True, text=True)
        self.assertEqual(run.returncode == 0, success, run.stdout + run.stderr)
        return run

    def test_fresh_setup_preserves_legacy_work_and_stages_tracked_sources(self):
        legacy = self.project / "void-packages"
        legacy.mkdir()
        self.git(legacy, "init", "-q", "-b", "legacy")
        (legacy / "xbps-src").touch()
        protected = {}
        for package in ("juniper-base-files", "juniper-motd", "juniper-release", "juniper-welcome"):
            protected[legacy / "srcpkgs" / package / "template"] = f"legacy {package}\n"
        protected[self.project / "packages/base/juniper-base-files/install"] = "legacy install\n"
        for path, content in protected.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        legacy_status = self.git(legacy, "status", "--porcelain=v1", "--untracked-files=all")

        self.assertIn("outside the legacy checkout", self.setup(legacy / "build", success=False).stderr)
        self.assertFalse((legacy / "build").exists())
        self.assertEqual(Path(self.setup().stdout.strip()), self.tree)
        self.assertEqual(self.git(self.tree, "rev-parse", "HEAD"), self.revision)
        self.assertEqual(self.git(self.tree, "rev-parse", "HEAD^"), self.first)
        self.assertEqual(self.git(self.tree, "branch", "--show-current"), "")
        self.assertEqual((self.tree / self.upstream_template).read_text(), "pinned upstream recipe\n")
        for package in ("juniper-release", "juniper-branding", "juniper-desktop-xfce", "juniper-pfetch",
                        "juniper-wallpapers"):
            with self.subTest(package=package):
                relative = Path(package) / "template"
                self.assertEqual((self.tree / "srcpkgs" / relative).read_bytes(),
                                 (self.project / "packages/base" / relative).read_bytes())
        self.assertTrue((self.tree / "srcpkgs/juniper-base-files/build").is_file())

        sync = self.script.parent / "sync-packages.sh"
        run = subprocess.run([sync, "--update", legacy], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Legacy checkout reserved", run.stderr)
        for path, content in protected.items():
            self.assertEqual(path.read_text(), content, path)
        self.assertEqual(self.git(legacy, "status", "--porcelain=v1", "--untracked-files=all"),
                         legacy_status)

        installed = self.tree / "srcpkgs/juniper-release/template"
        before = installed.stat().st_mtime_ns
        self.assertEqual(Path(self.setup().stdout.strip()), self.tree)
        self.assertEqual(installed.stat().st_mtime_ns, before)

    def test_fetch_leaves_checkout_untouched_and_new_pin_creates_a_new_tree(self):
        self.setup()
        local_work = self.tree / "srcpkgs/juniper-welcome/template"
        local_work.parent.mkdir()
        local_work.write_text("local only\n")
        candidate = self.commit("next upstream recipe\n")
        self.pin.write_text(f"{candidate}\n")
        self.assertIn("Pin is unavailable", self.setup(success=False).stderr)

        report = self.setup("--fetch")
        self.assertIn(candidate, report.stdout)
        self.assertEqual(self.git(self.store, "rev-parse", "refs/heads/master"), candidate)
        self.assertEqual(self.git(self.tree, "rev-parse", "HEAD"), self.revision)
        next_tree = self.build / f"void-packages-{candidate}"
        self.assertFalse(next_tree.exists())

        self.assertEqual(Path(self.setup().stdout.strip()), next_tree)
        self.assertEqual(self.git(next_tree, "rev-parse", "HEAD"), candidate)
        self.assertEqual(self.git(next_tree, "branch", "--show-current"), "")
        self.assertEqual((next_tree / self.upstream_template).read_text(), "next upstream recipe\n")
        self.assertEqual((self.tree / self.upstream_template).read_text(), "pinned upstream recipe\n")
        self.assertEqual(local_work.read_text(), "local only\n")

    def test_refuses_changes_in_existing_managed_worktree(self):
        self.setup()
        upstream = self.tree / self.upstream_template
        upstream.write_text("tracked local edit\n")
        self.assertIn("Tracked changes", self.setup(success=False).stderr)
        self.assertEqual(upstream.read_text(), "tracked local edit\n")

        upstream.write_text("pinned upstream recipe\n")
        template = self.tree / "srcpkgs/juniper-release/template"
        template.write_text("untracked local edit\n")
        self.assertIn(str(template), self.setup(success=False).stderr)
        self.assertEqual(template.read_text(), "untracked local edit\n")

    def test_refuses_a_foreign_build_store(self):
        foreign = self.root / "foreign build root"
        store = foreign / "void-packages.git"
        store.mkdir(parents=True)
        local_work = store / "local-notes"
        local_work.write_text("local only\n")
        self.assertIn("Expected the managed Void Git store", self.setup(foreign, success=False).stderr)
        self.assertEqual(local_work.read_text(), "local only\n")
        self.assertFalse((foreign / f"void-packages-{self.revision}").exists())

    def test_refuses_a_foreign_worktree(self):
        self.tree.mkdir(parents=True)
        local_work = self.tree / "local-notes"
        local_work.write_text("local only\n")
        self.assertIn("Expected the managed worktree", self.setup(success=False).stderr)
        self.assertEqual(local_work.read_text(), "local only\n")
        self.assertFalse((self.tree / "srcpkgs").exists())

    def test_refuses_to_stage_over_an_upstream_recipe(self):
        relative = Path("srcpkgs/juniper-release/template")
        template = self.upstream / relative
        template.parent.mkdir()
        template.write_text("upstream package\n")
        candidate = self.commit("new upstream recipe\n")
        self.pin.write_text(f"{candidate}\n")

        run = self.setup(success=False)
        candidate_tree = self.build / f"void-packages-{candidate}"
        self.assertIn("Upstream now tracks a Juniper recipe path", run.stderr)
        self.assertEqual((candidate_tree / relative).read_text(), "upstream package\n")
        self.assertFalse((candidate_tree / "srcpkgs/juniper-base-files").exists())

    def test_bootstrap_refuses_unknown_archives(self):
        self.setup()
        archive = "example-2_1.x86_64.xbps"
        data = b"locked binary input"
        (self.pin.parent / "build-root-x86_64.sha256").write_text(
            f"{hashlib.sha256(data).hexdigest()}  {archive}\n")
        cache = self.root / "cache"
        (cache / "packages").mkdir(parents=True)
        (cache / "packages" / archive).write_bytes(data)
        repo = self.tree / "hostdir/binpkgs/juniper-bootstrap"
        repo.mkdir(parents=True)
        old = repo / "example-1_1.x86_64.xbps"
        old.write_bytes(b"old binary input")

        run = subprocess.run([self.script.with_name("bootstrap-void-build"), cache],
                             env=self.env, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Archive outside the build lock", run.stderr)
        self.assertEqual(old.read_bytes(), b"old binary input")
        self.assertFalse((repo / archive).exists())


if __name__ == "__main__":
    unittest.main()
