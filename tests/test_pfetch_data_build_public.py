#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic, disposable tests of the exact standalone Pfetch data builder."""
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILDER = pathlib.Path("packages/juniper-release/build")
RECIPE = pathlib.Path("packages/base/juniper-pfetch")
LICENSE = pathlib.Path("LICENSES/GPL-3.0-or-later.txt")
WRKSRC = "pfetch-edb1a9aed4ca3eda5364f29a21ab231507b40346"
ARCHIVE = "juniper-pfetch-1.11.0.tar.gz"
EPOCH = 1738454400
PAYLOAD = {
    "pfetch": b"#!/bin/sh\nprintf 'synthetic pfetch fixture\\n'\n",
    "pfetch.1": b".TH PFETCH 1\n.SH NAME\nsynthetic pfetch fixture\n",
    "LICENSE": b"Synthetic fixture license text, not upstream MIT notice.\n",
}
PATCHED = PAYLOAD["pfetch"].replace(b"synthetic pfetch", b"patched synthetic pfetch")
PATCH = b"""--- a/pfetch
+++ b/pfetch
@@ -1,2 +1,2 @@
 #!/bin/sh
-printf 'synthetic pfetch fixture\\n'
+printf 'patched synthetic pfetch fixture\\n'
"""


class PfetchDataBuilder(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.repo = self.root / "source"
        for relative in (BUILDER, RECIPE / "template", RECIPE / "files/juniper-pfetch",
                         LICENSE, pathlib.Path("rootfs/usr/share/juniper/logo.txt")):
            target = self.repo / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)
        self.archive = self.root / "sources" / ARCHIVE
        self.archive.parent.mkdir()
        with tarfile.open(self.archive, "w:gz") as tar:
            for name, body in PAYLOAD.items():
                member = tarfile.TarInfo(f"{WRKSRC}/{name}")
                member.size = len(body)
                member.mode = 0o755 if name == "pfetch" else 0o644
                member.mtime = 100
                tar.addfile(member, io.BytesIO(body))
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        template = self.repo / RECIPE / "template"
        self.patch = self.repo / RECIPE / "patches/juniper-default.patch"
        self.patch.parent.mkdir()
        self.patch.write_bytes(PATCH)
        self.notice = self.repo / RECIPE / "UPSTREAM-LICENSE"
        self.notice.write_bytes(PAYLOAD["LICENSE"])
        body, replacements = re.subn(r"^checksum=[0-9a-f]{64}$", f"checksum={digest}",
                                     template.read_text(), flags=re.MULTILINE)
        self.assertEqual(replacements, 1)
        body, replacements = re.subn(r"^_patched_sha256=[0-9a-f]{64}$",
                                     "_patched_sha256=" + hashlib.sha256(PATCHED).hexdigest(),
                                     body, flags=re.MULTILINE)
        self.assertEqual(replacements, 1)
        template.write_text(body)
        self.work = self.root / "work"
        self.work.mkdir()
        self.stubdir = self.root / "bin"
        self.stubdir.mkdir()
        self.log = self.root / "xbps-create.json"
        # Prefer bsdtar; GNU tar suffices for this synthetic, known regular-file archive.
        tar = shutil.which("bsdtar") or shutil.which("tar")
        self.assertTrue(tar)
        (self.stubdir / "bsdtar").symlink_to(tar)
        stub = self.stubdir / "xbps-create"
        stub.write_text(f"#!{sys.executable}\nimport json, os, sys\n"
                        "with open(os.environ['XBPS_TEST_LOG'], 'x') as out:\n"
                        "    json.dump(sys.argv[1:], out)\n")
        stub.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.stubdir}:/usr/bin:/bin",
                        SOURCE_DATE_EPOCH=str(EPOCH), TZ="UTC", LC_ALL="C",
                        XBPS_TEST_LOG=str(self.log))

    def run_builder(self):
        return subprocess.run(["bash", str(self.repo / BUILDER), "2", "juniper-pfetch",
                               str(self.archive.parent)], cwd=self.work, env=self.env,
                              capture_output=True, text=True, timeout=15)

    def test_missing_source_refuses_before_create(self):
        self.archive.unlink()
        self.assertNotEqual(self.run_builder().returncode, 0)
        self.assertFalse(self.log.exists())

    def test_mutated_source_refuses_before_create(self):
        self.archive.write_bytes(self.archive.read_bytes() + b"tampered")
        self.assertNotEqual(self.run_builder().returncode, 0)
        self.assertFalse(self.log.exists())

    def test_wrong_patched_output_refuses_before_create(self):
        self.patch.write_bytes(PATCH.replace(b"patched synthetic", b"different synthetic"))
        self.assertNotEqual(self.run_builder().returncode, 0)
        self.assertFalse(self.log.exists())

    def test_wrong_notice_refuses_before_create(self):
        self.notice.write_bytes(b"other notice\n")
        self.assertNotEqual(self.run_builder().returncode, 0)
        self.assertFalse(self.log.exists())

    def test_corrected_builder_stages_license_and_expected_payload(self):
        result = self.run_builder()
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(self.log.read_text())
        self.assertEqual(args[args.index("-A") + 1], "noarch")
        self.assertEqual(args[args.index("-n") + 1], "juniper-pfetch-1.11.0_4")
        self.assertEqual(args[args.index("-D") + 1], "juniper-branding>=0.1_7")
        self.assertEqual(args[args.index("-C") + 1], "pfetch>=0")
        self.assertNotIn("-R", args)
        self.assertEqual(args[args.index("-l") + 1], "MIT AND GPL-3.0-or-later")
        dest = pathlib.Path(args[-1])
        self.assertEqual(dest, self.work / "juniper-pfetch-tree")
        expected = {
            "usr/bin/juniper-pfetch": ((self.repo / RECIPE / "files/juniper-pfetch").read_bytes(), 0o755),
            "usr/bin/pfetch": (PATCHED, 0o755),
            "usr/share/man/man1/pfetch.1": (PAYLOAD["pfetch.1"], 0o644),
            "usr/share/licenses/juniper-pfetch/LICENSE": (PAYLOAD["LICENSE"], 0o644),
            "usr/share/licenses/juniper-pfetch/GPL-3.0-or-later.txt": ((self.repo / LICENSE).read_bytes(), 0o644),
        }
        links = {"usr/libexec/juniper/pfetch": "../../bin/pfetch",
                 "usr/share/man/man1/juniper-pfetch.1": "pfetch.1"}
        self.assertEqual({str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_symlink()}, set(links))
        for name, target in links.items():
            path = dest / name
            self.assertEqual(os.readlink(path), target)
            self.assertTrue(path.is_file())
            self.assertEqual(path.lstat().st_mtime, EPOCH)
        self.assertEqual({str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file() and not p.is_symlink()},
                         set(expected))
        for name, (body, mode) in expected.items():
            path = dest / name
            self.assertEqual(path.read_bytes(), body, name)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode, name)
            self.assertEqual(path.stat().st_mtime, EPOCH, name)
        for path in [dest, *dest.rglob("*")]:
            self.assertEqual(path.stat().st_mtime, EPOCH, str(path))

if __name__ == "__main__":
    unittest.main(verbosity=2)
