# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise package synchronization against an isolated copy of the real recipes."""
from pathlib import Path
import json
import hashlib
import shutil
import stat
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]


class SyncPackagesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script = self.root / "scripts/sync-packages.sh"
        self.script.parent.mkdir()
        shutil.copy2(PROJECT / "scripts/sync-packages.sh", self.script)
        for name in ("bootstrap", "packages/base", "rootfs", "LICENSES"):
            shutil.copytree(PROJECT / name, self.root / name)
        # These tests check isolated source staging, not actual package contents.
        # Fill ONLY intentionally omitted upstream inputs with synthetic fixtures.
        manifest_bytes = (PROJECT / "bootstrap/void-base-files-stage.json").read_bytes()
        self.assertEqual(hashlib.sha256(manifest_bytes).hexdigest(),
                         "6bfdc4354368b8b421fcd723ea9534d6d3b5ae35d25374b1f2cb3da40bd20151")
        for entry in json.loads(manifest_bytes)["files"]:
            relative = Path(entry["target"])
            self.assertFalse(relative.is_absolute() or ".." in relative.parts)
            self.assertTrue(relative.is_relative_to("packages/base/juniper-base-files/files"))
            fixture = self.root / relative
            if not fixture.exists():
                fixture.parent.mkdir(parents=True, exist_ok=True)
                fixture.write_text("synthetic omitted upstream file for staging test\n")
        self.manifest = self.root / "packages/base/juniper-base-files/manifest"
        revision = (self.root / "bootstrap/void-packages.commit").read_text().strip()
        self.tree = self.root / ".juniper-build" / f"void-packages-{revision}"
        self.srcpkgs = self.tree / "srcpkgs"
        self.srcpkgs.mkdir(parents=True)
        (self.tree / "xbps-src").touch()

    def sync(self, *args, success=True):
        run = subprocess.run([self.script, *args], capture_output=True, text=True)
        self.assertEqual(run.returncode == 0, success, run.stdout + run.stderr)
        return run

    def test_declared_modes_and_idempotence(self):
        self.manifest.write_text(self.manifest.read_text().replace("600 etc/securetty", "0600 etc/securetty"))
        self.sync()
        expected = {
            "juniper-base-files/files/etc/securetty": 0o600,
            "juniper-base-files/files/etc/profile": 0o644,
            "juniper-base-files/files/usr/bin/vkpurge": 0o755,
            "juniper-base-files/build": 0o755,
            "juniper-base-files/manifest": 0o644,
            "juniper-base-files/INSTALL": 0o644,
            "juniper-base-files/os-release": 0o644,
            "juniper-release/template": 0o644,
            "juniper-release/files/version": 0o644,
            "juniper-release/files/logo.txt": 0o644,
            "juniper-branding/template": 0o644,
            "juniper-branding/files/fastfetch.jsonc": 0o644,
            "juniper-branding/files/logo.txt": 0o644,
            "juniper-branding/files/juniper-fetch": 0o755,
            "juniper-branding/files/juniper-motd": 0o755,
            "juniper-branding/files/motd.sh": 0o644,
            "juniper-branding/files/hyfetch.json": 0o644,
            "juniper-pfetch/files/juniper-pfetch": 0o755,
            "juniper-pfetch/files/GPL-3.0-or-later.txt": 0o644,
            "juniper-pfetch/files/UPSTREAM-LICENSE": 0o644,
            "juniper-pfetch/patches/juniper-default.patch": 0o644,
            "juniper-wallpapers/template": 0o644,
            "juniper-wallpapers/files/ARTWORK-NOTICE": 0o644,
            "juniper-wallpapers/files/CC-BY-4.0.txt": 0o644,
            "juniper-branding/files/CC-BY-4.0.txt": 0o644,
            "juniper-desktop-xfce/files/ARTWORK-NOTICE": 0o644,
            "juniper-release/files/CC-BY-4.0.txt": 0o644,
            "juniper-boot-defaults/build": 0o755,
            "juniper-desktop-xfce/template": 0o644,
            "juniper-desktop-xfce/files/gtk.css": 0o644,
            "juniper-desktop-xfce/files/logo.txt": 0o644,
        }
        for package, assets in {
            "juniper-branding": ("logo-v1.tsv", "render.awk", "screenfetch-logo.sh"),
            "juniper-wallpapers": ("juniper.jpg", "meadows.jpg", "mountain.jpg", "old-growth.jpg", "winter.jpg"),
        }.items():
            for asset in assets:
                name = f"{package}/files/{asset}"
                expected[name] = 0o644
                self.assertEqual((self.srcpkgs / name).read_bytes(),
                                 (self.root / "packages/base" / name).read_bytes())
        for name, mode in expected.items():
            self.assertEqual(stat.S_IMODE((self.srcpkgs / name).stat().st_mode), mode, name)
        self.assertFalse(list((self.srcpkgs / "juniper-desktop-xfce/files").glob("*.jpg")))
        self.assertEqual((self.srcpkgs / "juniper-pfetch/patches/juniper-default.patch").read_bytes(),
                         (self.root / "packages/base/juniper-pfetch/patches/juniper-default.patch").read_bytes())
        self.assertEqual((self.srcpkgs / "juniper-release/files/logo.txt").read_bytes(),
                         (self.srcpkgs / "juniper-desktop-xfce/files/logo.txt").read_bytes())
        self.assertEqual(self.sync().stdout, "")

    def test_conflicts_require_update_before_any_copy(self):
        self.sync()
        base = self.srcpkgs / "juniper-base-files"
        private = base / "files/etc/securetty"
        private.chmod(0o644)
        (base / "build").chmod(0o775)  # Still executable, but the wrong mode.
        template = self.srcpkgs / "juniper-release/template"
        template.write_text("local edit\n")
        missing = base / "files/etc/profile"
        missing.unlink()
        report = self.sync(success=False).stderr
        for path in (private, base / "build", template):
            self.assertIn(str(path), report)
        self.assertFalse(missing.exists())
        self.assertEqual(template.read_text(), "local edit\n")
        self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o644)
        self.sync("--update")
        backup, = self.tree.glob(".juniper-sync-backup.*")
        self.assertEqual((backup / "juniper-release/template").read_text(), "local edit\n")
        self.assertEqual(stat.S_IMODE((backup / "juniper-base-files/files/etc/securetty").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((base / "build").stat().st_mode), 0o755)
        self.assertTrue(missing.is_file())
        self.assertEqual(template.read_bytes(), (self.root / "packages/base/juniper-release/template").read_bytes())
        self.assertEqual(self.sync().stdout, "")

    def test_invalid_entries_never_stage_a_partial_package(self):
        valid = "600 etc/securetty\n"
        (self.manifest.parent / "files/alias").symlink_to(self.root / "rootfs/etc/os-release")
        for entry in ("888 etc/profile", "u+x etc/profile", "12345 etc/profile", "644",
                      "644 /absolute", "644 etc/../file", "644 etc//profile",
                      "644 etc/./profile", "755 etc/securetty", "644 alias", "644 etc/missing"):
            with self.subTest(entry=entry):
                # An invalid final line must be checked even without a trailing newline.
                self.manifest.write_text(valid + entry)
                self.sync("--update", success=False)
                self.assertEqual(list(self.srcpkgs.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
