#!/usr/bin/env python3
"""Test the installed GRUB input archive boundary without network or real packages."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


script = Path(__file__).resolve().parents[1] / "bootstrap/installed-grub-inputs.py"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class InstalledGrubInputs(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.recipe = self.root / "recipe"
        self.recipe.mkdir()
        self.inputs = self.root / "inputs"
        (self.inputs / "void").mkdir(parents=True)
        for lock, path in (("sources.sha256", self.inputs / "source.tar.xz"),
                           ("toolchain.sha256", self.inputs / "void/tool.xbps")):
            path.write_bytes(path.name.encode())
            (self.recipe / lock).write_text(f"{digest(path)}  {path.name}\n")
        self.archive = self.root / "staged.tar"

    def command(self, *arguments):
        return subprocess.run([sys.executable, "-B", script, "--recipe", self.recipe, *arguments],
                              capture_output=True, text=True, check=False)

    def test_reproducible_archive_and_unpack(self):
        for archive in (self.archive, self.root / "replay.tar"):
            result = self.command("seal", self.inputs, archive)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.archive.read_bytes(), (self.root / "replay.tar").read_bytes())
        output = self.root / "unpacked"
        result = self.command("unpack", self.archive, output, "--sha256", digest(self.archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(digest(output / "void/tool.xbps"), digest(self.inputs / "void/tool.xbps"))
        self.assertEqual(digest(output / "source.tar.xz"), digest(self.inputs / "source.tar.xz"))

    def test_rejects_unreviewed_archive_before_creating_output(self):
        result = self.command("seal", self.inputs, self.archive)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / "unpacked"
        result = self.command("unpack", self.archive, output, "--sha256", "0" * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn("archive digest mismatch", result.stderr)
        self.assertFalse(output.exists())

    def test_rejects_changed_inputs_and_duplicates(self):
        source = self.inputs / "source.tar.xz"
        source.write_bytes(b"different")
        result = self.command("seal", self.inputs, self.archive)
        self.assertEqual(result.returncode, 1)
        self.assertIn("input digest mismatch", result.stderr)
        self.assertFalse(self.archive.exists())
        lock = self.recipe / "sources.sha256"
        lock.write_text(lock.read_text() * 2)
        result = self.command("seal", self.inputs, self.archive)
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate input", result.stderr)


if __name__ == "__main__":
    unittest.main()
