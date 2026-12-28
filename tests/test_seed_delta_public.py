#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline rejection tests with synthetic metadata and empty lockfiles."""
import hashlib
import json
import os
import plistlib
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



class SeedDeltaCompatibility(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "bootstrap"
        self.source.mkdir()
        for name in ("fetch.py", "verify-seed-delta.py"):
            shutil.copyfile(ROOT / "bootstrap" / name, self.source / name)
        self.constants = runpy.run_path(str(self.source / "fetch.py"))

    def test_path_and_fd_verify_reject_tampering_and_nonregular(self):
        verify = self.constants["verify"]
        content = b"fixture"
        digest = hashlib.sha256(content).hexdigest()
        archive = self.root / "archive"
        archive.write_bytes(content)
        verify(archive, digest)
        with archive.open("rb") as stream:
            verify(stream.fileno(), digest)
        archive.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            verify(archive, digest)
        link = self.root / "link"
        link.symlink_to(archive)
        with self.assertRaises(OSError):
            verify(link, digest)
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            verify(fifo, digest)
        fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        try:
            with self.assertRaises(ValueError):
                verify(fd, digest)
        finally:
            os.close(fd)

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl")
    def test_successful_seed_delta_cli_synthetic_authority(self):
        def digest(data):
            return hashlib.sha256(data).hexdigest()
        package = b"synthetic package"
        tools = b"synthetic static authority"
        name = "fixture-2_1.x86_64.xbps"
        old = "fixture-1_1.x86_64.xbps"
        (self.root / self.constants["TOOLS"]).write_bytes(tools)
        path = self.source / "fetch.py"
        path.write_text(path.read_text().replace(self.constants["TOOLS_HASH"], digest(tools)))
        (self.source / "x86_64.sha256").write_text(f"{digest(b'old')}  {old}\n")
        (self.source / "xfce-x86_64.sha256").write_text("")
        packages = self.root / "packages"
        packages.mkdir()
        archive = packages / name
        archive.write_bytes(package)
        signature = archive.with_name(name + ".sig2")
        key = self.root / "test-private.pem"
        pub = self.root / "test-public.pem"
        ssl = shutil.which("openssl")
        subprocess.run([ssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                        "-out", key], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([ssl, "pkey", "-in", key, "-pubout", "-out", pub], check=True)
        subprocess.run([ssl, "dgst", "-sha256", "-sign", key, "-out", signature, archive], check=True)
        key.unlink()
        props = {"architecture": "x86_64", "pkgver": "fixture-2_1", "pkgname": "fixture",
                 "license": "MIT", "source-revisions": "fixture-revision"}
        mockbin = self.root / "bin"
        mockbin.mkdir()
        bsdtar = mockbin / "bsdtar"
        bsdtar.write_text(f"#!{sys.executable}\nimport sys\n"
                          f"sys.stdout.buffer.write({plistlib.dumps({'public-key': pub.read_bytes()})!r}"
                          f" if sys.argv[-1].endswith('.plist') and '/keys/' in sys.argv[-1]"
                          f" else {plistlib.dumps(props)!r})\n")
        bsdtar.chmod(0o755)
        (mockbin / "openssl").symlink_to(ssl)
        manifest = {"schema": 1, "static_xbps_sha256": digest(tools),
                    "void_xbps_fingerprint": self.constants["KEY"].removesuffix(".plist"),
                    "packages": [{"lock": "x86_64.sha256", "replaced": "fixture-1_1",
                                  "pkgver": "fixture-2_1", "archive": name,
                                  "baseline_sha256": digest(b"old"), "sha256": digest(package),
                                  "signature_sha256": digest(signature.read_bytes()),
                                  "license": "MIT", "source-revisions": "fixture-revision"}]}
        mf = self.root / "manifest.json"
        mf.write_text(json.dumps(manifest))
        output = self.root / "output"
        env = dict(os.environ, PATH=str(mockbin))
        cmd = [sys.executable, "-B", self.source / "verify-seed-delta.py",
               self.root, mf, output]
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((output / "x86_64.sha256").read_text(), f"{digest(package)}  {name}\n")
        bad = self.root / "rejected"
        archive.write_bytes(b"tampered")
        result = subprocess.run([*cmd[:-1], bad], env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(bad.exists())


if __name__ == "__main__":
    unittest.main()
