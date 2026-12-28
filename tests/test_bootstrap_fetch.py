# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import importlib.util
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fetch", ROOT / "bootstrap/fetch.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lock = self.root / "lock"
        self.name = "pkg-1_1.x86_64.xbps"
        self.archive = b"example archive"
        self.lock.write_text(f"{digest(self.archive)}  {self.name}\n")

    def test_exact_locks(self):
        paths = ROOT / "bootstrap"
        self.assertEqual(len(fetch.lock_entries([paths / "x86_64.sha256",
                                                 paths / "xfce-x86_64.sha256",
                                                 ROOT / "tests/kernel-x86_64.sha256"])), 443)
        self.assertEqual(len(fetch.lock_entries([paths / "build-root-x86_64.sha256"])), 77)

    def test_prevalidate_before_io(self):
        for bad in ("../pkg.x86_64.xbps", "/pkg.x86_64.xbps", "bad/pkg.x86_64.xbps",
                    "pkg.x86_64.xbps?q", "pkg.x86_64.xbps#x"):
            with self.subTest(bad=bad):
                self.lock.write_text(f"{digest(b'x')}  {bad}\n")
                with patch.object(fetch, "cache_directory") as cache, self.assertRaises(ValueError):
                    fetch.populate(self.root / "cache", fetch.MIRROR, [self.lock])
                cache.assert_not_called()

    def test_collision(self):
        with self.lock.open("a") as out:
            out.write(f"{digest(self.archive)}  bootstrap/{self.name}\n")
        with self.assertRaises(ValueError):
            fetch.lock_entries([self.lock])

    def test_invalid_digest(self):
        self.lock.write_text(f"{'A'*64}  {self.name}\n")
        with self.assertRaises(ValueError):
            fetch.lock_entries([self.lock])

    def test_no_follow_cache_directory(self):
        (self.root / "target").mkdir()
        (self.root / "link").symlink_to(self.root / "target", target_is_directory=True)
        for cache in (self.root / "link", self.root / "link" / "new"):
            with self.assertRaises(OSError), fetch.cache_directory(cache, True):
                pass
        self.assertFalse((self.root / "target/new").exists())

    def test_regular_only(self):
        with fetch.cache_directory(self.root, False) as parent:
            (self.root / "data").write_bytes(self.archive)
            (self.root / "link").symlink_to(self.root / "data")
            os.mkfifo(self.root / "fifo")
            for name in ("link", "fifo"):
                with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                    fetch.open_regular(parent, name)

    def test_verify_only_missing_does_not_download(self):
        with fetch.cache_directory(self.root, False) as parent, patch.object(fetch.subprocess, "run") as run:
            with self.assertRaises(FileNotFoundError):
                fetch.acquire(parent, "missing", "https://example.invalid", lambda _: None, True)
            run.assert_not_called()
        self.assertFalse((self.root / "missing").exists())

    def test_preserve_existing_wrong_digest(self):
        path = self.root / "data"
        path.write_bytes(b"wrong")
        with fetch.cache_directory(self.root, False) as parent, patch.object(fetch.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                fetch.acquire(parent, "data", "https://example.invalid",
                              lambda fd: fetch.verify(fd, digest(self.archive)), False)
            run.assert_not_called()
        self.assertEqual(path.read_bytes(), b"wrong")

    def test_atomic_fetch(self):
        def fake_curl(argv, **kwargs):
            Path(argv[argv.index("-o") + 1]).write_bytes(self.archive)
        with fetch.cache_directory(self.root, False) as parent, patch.object(fetch.subprocess, "run", fake_curl):
            fd = fetch.acquire(parent, "data", "https://example.invalid",
                               lambda fd: fetch.verify(fd, digest(self.archive)), False)
            os.close(fd)
        self.assertEqual((self.root / "data").read_bytes(), self.archive)
        self.assertFalse(list(self.root.glob(".fetch-*")))

    def test_race_winner_reverified(self):
        def fake_curl(argv, **kwargs):
            Path(argv[argv.index("-o") + 1]).write_bytes(self.archive)
            (self.root / "data").write_bytes(b"wrong")
        with fetch.cache_directory(self.root, False) as parent, patch.object(fetch.subprocess, "run", fake_curl):
            with self.assertRaises(ValueError):
                fetch.acquire(parent, "data", "https://example.invalid",
                              lambda fd: fetch.verify(fd, digest(self.archive)), False)
        self.assertEqual((self.root / "data").read_bytes(), b"wrong")
        self.assertFalse(list(self.root.glob(".fetch-*")))

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl")
    def test_cli_verify_signature_and_no_download(self):
        project = self.root / "project"
        bootstrap = project / "bootstrap"
        bootstrap.mkdir(parents=True)
        cache = self.root / "cache"
        (cache / "packages").mkdir(parents=True)
        (cache / "sources").mkdir()
        tools = b"synthetic static archive"
        (cache / fetch.TOOLS).write_bytes(tools)
        body = (ROOT / "bootstrap/fetch.py").read_text().replace(fetch.TOOLS_HASH, digest(tools))
        script = bootstrap / "fetch.py"
        script.write_text(body)
        (bootstrap / "build-root-x86_64.sha256").write_text(self.lock.read_text())
        recipe = project / "packages/base/juniper-pfetch/template"
        recipe.parent.mkdir(parents=True)
        source = b"synthetic pfetch"
        recipe.write_text(f'distfiles="https://example.invalid/x>source.tar.gz"\nchecksum={digest(source)}\n')
        (cache / "sources/source.tar.gz").write_bytes(source)
        archive = cache / "packages" / self.name
        archive.write_bytes(self.archive)
        key = self.root / "test-key.pem"
        pub = self.root / "test-pub.pem"
        sig = archive.with_name(archive.name + ".sig2")
        openssl = shutil.which("openssl")
        subprocess.run([openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                        "-out", key], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([openssl, "pkey", "-in", key, "-pubout", "-out", pub], check=True)
        subprocess.run([openssl, "dgst", "-sha256", "-sign", key, "-out", sig, archive], check=True)
        key.unlink()
        tools_dir = self.root / "bin"
        tools_dir.mkdir()
        (tools_dir / "openssl").symlink_to(openssl)
        tar = tools_dir / "bsdtar"
        tar.write_text(f"#!{sys.executable}\nimport sys\nsys.stdout.buffer.write({plistlib.dumps({'public-key': pub.read_bytes()})!r})\n")
        tar.chmod(0o755)
        env = dict(os.environ, PATH=str(tools_dir))
        cmd = [sys.executable, str(script), str(cache), "--build-root", "--verify-only"]
        before = {p.relative_to(cache): p.read_bytes() for p in cache.rglob("*") if p.is_file()}
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, {p.relative_to(cache): p.read_bytes() for p in cache.rglob("*") if p.is_file()})
        signature = sig.read_bytes()
        sig.write_bytes(bytes([signature[0] ^ 1]) + signature[1:])
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
