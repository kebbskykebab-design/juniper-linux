#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-only checks for the 0.4 test lock. No archives are admitted by this test."""
from collections import Counter
import csv
import hashlib
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
verifier = runpy.run_path(str(HERE.parent / "scripts/candidate_inputs.py"))
pinned = verifier["pinned"]


class Candidate(unittest.TestCase):
    def setUp(self):
        path = pinned(verifier["LOCK"], verifier["LOCK_SHA"])
        with path.open() as stream:
            self.rows = list(csv.DictReader(stream, delimiter="\t"))

    def test_locked_build_recipes(self):
        project = HERE.parent
        recipes = project / "packages/base"
        checks = (
            ("juniper-installed-pam", "build-roots", 21, 81, 7,
             "b0dcf1f76dcdc75a6db634483eb182ea88e1ee230467aa2c37c6e1fbbe86875f",
             "45e565b4cff2f1fd81cdb1492ce33ac98edf35ae5cc1fcea4c0ba302eb3d1e5d"),
            ("juniper-gst-plugins-bad1-qa", "roots", 72, 520, 5,
             "c1650e6f052a56c3686c4d7a5b0c8bd27684583240f11680696485b5f12ac571",
             "7e0bb1b97ef6985c0ad2dba5e2d2594771dc03d2d781f9640550e9688cc545a0"),
            ("juniper-parole-qa", "roots", 17, 320, 3,
             "286c467672828d2aaa335b99e78ab0ce278719677ca18fc1d869e08e0c2598ed",
             "f81b45594248d4e5f46c75229c5978be2c580a3bedf2014f13baf6ef40d507bb"),
            ("juniper-python3-qa", "roots", 17, 108, 4,
             "43f995935c90f1d834134e394b49308917b1e38d13c3eb991b47e95863199a96",
             "86e00b68457b84ff8938b29ba81f0633d548d82d2715aafcd5e40c952509969e"),
            ("juniper-ffmpeg6-qa", "roots", 53, 394, 5,
             "3ebdd381bc32aabf6020ae19a7054b8245420d586a8f77a4a3f78073672f51eb",
             "fb39284cfbff47c8ad42f52361e289d15f951e2956358de9b53436bd04c4ee47"),
        )
        for name, roots, count, pairs, inputs, source_sha, tool_sha in checks:
            with self.subTest(recipe=name):
                folder = recipes / name
                subprocess.run(["bash", "-n", folder / "build"], check=True)
                root_names = (folder / roots).read_text().splitlines()
                self.assertEqual(len(root_names), count)
                self.assertEqual(len(set(root_names)), count)
                for root in root_names:
                    self.assertRegex(root, r"^[A-Za-z0-9][A-Za-z0-9+._~-]*$")
                files = {}
                for lock, sha, expected in (("sources.sha256", source_sha, inputs),
                                             ("toolchain.sha256", tool_sha, pairs * 2)):
                    lines = pinned(folder / lock, sha).read_text().splitlines()
                    self.assertEqual(len(lines), expected)
                    files[lock] = set()
                    for line in lines:
                        self.assertRegex(line, r"^[0-9a-f]{64}  [A-Za-z0-9][A-Za-z0-9+._~-]*$")
                        files[lock].add(line[66:])
                    self.assertEqual(len(files[lock]), expected)
                tools = files["toolchain.sha256"]
                bodies = {n for n in tools if n.endswith(".xbps")}
                self.assertEqual(tools, bodies | {n + ".sig2" for n in bodies})
                self.assertIn(verifier["STATIC"], files["sources.sha256"])
        codec = recipes / "juniper-gst-plugins-bad1-qa"
        revision = (project / "bootstrap/void-packages.commit").read_text().strip()
        self.assertIn(f"  void-packages-{revision}.tar\n", (codec / "sources.sha256").read_text())
        pinned(codec / "context.patch", "7cefc0065f8602687c570fc8f128d9b408bed48ab9bc7db5dfbecb7bc560f69a")
        pinned(codec / "patched.sha256", "9ad541a7873ecb17d2e58d6d50aa1bea397571593f5ca6477465b8c13b266f6e")
        expected = {r["archive"]: r["sha256"] for r in self.rows if r["signer"] == "qa"}
        self.assertIn(expected["gst-plugins-bad1-1.28.9_3.x86_64.xbps"], (codec / "build").read_text())

    def test_maintenance(self):
        first = verifier["refresh_rows"](self.rows)
        rows = verifier["maintenance_rows"](first)
        self.assertEqual(len(rows), 450)
        self.assertEqual(Counter(r["signer"] for r in rows), {"void": 431, "qa": 19})
        self.assertEqual(sum(r["sha256"] != q["sha256"] for q, r in zip(first, rows)), 31)
        self.assertEqual(rows[-1]["archive"], "libsubid-4.20.5_1.x86_64.xbps")
        self.assertEqual(rows[-1]["profiles"], "cli,xfce")
        for profile, count, qa in (("live", 71, 6), ("cli", 103, 15), ("xfce", 446, 19)):
            group = [r for r in rows if profile in r["profiles"].split(",")]
            self.assertEqual((len(group), sum(r["signer"] == "qa" for r in group)), (count, qa))
            self.assertEqual(len({r["archive"].rsplit("-", 1)[0] for r in group}), count)
        live = verifier["live_rows"](rows, refresh=True)
        self.assertEqual({r["archive"] for r in live if r not in first and r["signer"] == "void"},
                         {"libarchive-3.8.12_1.x86_64.xbps", "liblzma-5.8.5_1.x86_64.xbps"})
        local = {r["archive"]: r["sha256"] for r in rows if r["signer"] == "qa"}
        base = HERE.parent / "packages/base"
        for package, recipe in (("gst-plugins-bad1-1.28.10_3", "juniper-gst-plugins-bad1-qa"),
                                ("parole-4.20.1_2", "juniper-parole-qa"),
                                ("python3-3.14.11_2", "juniper-python3-qa")):
            self.assertIn(local[package + ".x86_64.xbps"], (base / recipe / "build").read_text())
        codec = base / "juniper-gst-plugins-bad1-qa/security"
        pinned(codec / "sources.sha256", "79580e44f1f75e96e6b960bd6d399f08370a290c6fcb2c53425156c2779b2089")
        pinned(codec / "context.patch", "5bc462767b9624fcb5f2f2300461c86dd861c6d3efaaeb3514f34cf5990debbc")
        pinned(codec / "patched.sha256", "7cf55ac88eaf8599e46a27a400c51d94e7ee6b55cd23cbef9385ab6bc0717435")
        for folder, digest in (("juniper-parole-qa", "50c018c62a71343c247738e53b0ddbb81c5c0184d5fa3099f7ee705579c8fe97"),
                               ("juniper-python3-qa", "cdbf7ed4c6c0aa8f92aeb99df81f3135e01d530f36fdffa42133cb6f73681687")):
            path = base / folder
            for line in pinned(path / "patched.sha256", digest).read_text().splitlines():
                if line.endswith(("Juniper-changes", "single-inhibitor.patch")):
                    pinned(path / Path(line[66:]).name, line[:64])

    def test_maintenance_separation(self):
        first = verifier["refresh_rows"](self.rows)
        current = verifier["maintenance_rows"](first)
        for previous in (self.rows, current, first[:-1], first + first[:1]):
            with self.assertRaises(ValueError):
                verifier["maintenance_rows"](previous)
        with self.assertRaises(ValueError):
            verifier["qa_key"](refresh=True, maintenance=True)
        identities = [verifier["qa_key"](**opts) for opts in ({}, {"refresh": True}, {"maintenance": True})]
        self.assertTrue(all(len(set(column)) == 3 for column in zip(*identities)))
        for script in ("scripts/candidate_inputs.py", "scripts/build-installer-qa.py"):
            bad = subprocess.run([sys.executable, "-B", HERE.parent / script, "--refresh", "--maintenance"],
                                 capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("not allowed with argument", bad.stderr)

    def test_components(self):
        first = verifier["refresh_rows"](self.rows)
        old = verifier["maintenance_rows"](first)
        rows = verifier["components_rows"](old)
        self.assertEqual(len(rows), 450)
        self.assertEqual(Counter(r["signer"] for r in rows), {"void": 421, "qa": 29})
        self.assertEqual(sum(r["sha256"] != q["sha256"] for q, r in zip(old, rows)), 33)
        for profile, count, qa in (("live", 71, 6), ("cli", 103, 15), ("xfce", 446, 29)):
            group = [r for r in rows if profile in r["profiles"].split(",")]
            self.assertEqual((len(group), sum(r["signer"] == "qa" for r in group)), (count, qa))
            self.assertEqual(len({r["archive"].rsplit("-", 1)[0] for r in group}), count)
        live = verifier["live_rows"]
        self.assertEqual([r["sha256"] for r in live(rows, refresh=True)],
                         [r["sha256"] for r in live(old, refresh=True)])
        self.assertEqual({r["profiles"]: r["archive"] for r in rows if r["archive"].startswith("runit-void-")},
                         {"live": "runit-void-20250212_4.x86_64.xbps",
                          "cli,xfce": "runit-void-20250212_6.x86_64.xbps"})
        folder = HERE.parent / "packages/base/juniper-ffmpeg6-qa"
        pinned(folder / "patched.sha256", "4fe320f51cd1ec68271ef13140cbe096cc7f7b28b06a177394891b17766b475c")
        pinned(folder / "roots", "155a2d3a8241d7fafdfbe4b4d1ed456c8ff4445a6d43dcc3df6564c4a0131516")
        pinned(folder / "prepare.py", "c6988e2806b1ae6285822709277a531022bddc91d9517a847dca3b9b2d92cd2f")
        pinned(folder / "build", "0e36e24539465b4af93a85dac7ebc6ceba737bba4cc0b06f7b6d95bd27274264")
        outputs = pinned(folder / "outputs.sha256", "00cbec68f26bf56c3b1462e99153b9edfbf0db8b5c42c161ffc03faf5b0120c4")
        selected = {r["archive"]: r["sha256"] for r in rows if r["signer"] == "qa" and r["profiles"] == "xfce"
                    and r["archive"].endswith("-6.1.7_1.x86_64.xbps")}
        expected = {line[66:]: line[:64] for line in outputs.read_text().splitlines()}
        for name in ("ffmpeg6-devel", "libavresample6"):
            expected.pop(name + "-6.1.7_1.x86_64.xbps")
        self.assertEqual(len(expected), 10)
        self.assertEqual(selected, expected)

    def test_components_separation(self):
        first = verifier["refresh_rows"](self.rows)
        old = verifier["maintenance_rows"](first)
        current = verifier["components_rows"](old)
        for wrong in (self.rows, first, current, old[:-1], old + old[:1]):
            with self.assertRaises(ValueError):
                verifier["components_rows"](wrong)
        for flag in ("refresh", "maintenance"):
            with self.assertRaises(ValueError):
                verifier["qa_key"](components=True, **{flag: True})
            for script in ("scripts/candidate_inputs.py", "scripts/build-installer-qa.py"):
                run = subprocess.run([sys.executable, "-B", HERE.parent / script, "--components", "--" + flag],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 2)
                self.assertIn("not allowed with argument", run.stderr)
        keys = [verifier["qa_key"](**opts) for opts in
                ({}, {"refresh": True}, {"maintenance": True}, {"components": True})]
        self.assertTrue(all(len(set(column)) == 4 for column in zip(*keys)))

    def test_security_refresh(self):
        rows = verifier["refresh_rows"](self.rows)
        self.assertEqual(len(rows), 449)
        self.assertEqual(Counter(r["signer"] for r in rows), {"void": 432, "qa": 17})
        changed = [r for before, r in zip(self.rows, rows) if r["sha256"] != before["sha256"]]
        self.assertEqual(len(changed), 6)
        self.assertEqual(sum(a != b for a, b in zip(self.rows, rows)), 18)
        for profile, count, qa in (("live", 71, 6), ("cli", 102, 15), ("xfce", 445, 17)):
            group = [r for r in rows if profile in r["profiles"].split(",")]
            self.assertEqual((len(group), sum(r["signer"] == "qa" for r in group)), (count, qa))
            self.assertEqual(len({r["archive"].rsplit("-", 1)[0] for r in group}), count)
            runit = [r["archive"] for r in group if r["archive"].startswith("runit-void-")]
            self.assertEqual(runit, ["runit-void-20250212_%s.x86_64.xbps" % (4 if profile == "live" else 6)])
        self.assertEqual(len(verifier["live_rows"](rows, refresh=True)), 71)
        for wrong, refresh in ((rows, False), (self.rows, True)):
            with self.assertRaisesRegex(ValueError, "live package"):
                verifier["live_rows"](wrong, refresh=refresh)
        with self.assertRaises(ValueError):
            verifier["refresh_rows"](rows)

        folder = HERE.parent / "packages/base"
        pam = folder / "juniper-installed-pam"
        ssl = folder / "juniper-openssl-qa"
        for script in (ssl / "build", ssl / "test-target", HERE / "verify-refresh-04"):
            subprocess.run(["bash", "-n", script], check=True)
        for file, digest, count in (
            (pam / "refresh.sha256", "1ec048f603ba680fd0aad02892888ea227227b34892f0e56f9ba34ee230892c0", 7),
            (ssl / "sources.sha256", "a984621f93b467813e25e74d8be3fb3afa35314630e785b729c9b7670151d947", 10),
            (ssl / "toolchain.sha256", "b548dc13b265a7d6f61dcd561560d17f364f6a3b387dcd7659c9a938a983cb4e", 170),
        ):
            lines = pinned(file, digest).read_text().splitlines()
            self.assertEqual(len(lines), count)
            self.assertEqual(len({s[66:] for s in lines}), count)
            for line in lines:
                self.assertRegex(line, r"^[0-9a-f]{64}  [A-Za-z0-9][A-Za-z0-9+._~-]*$")
        pinned(ssl / "template.patch", "344267c961c80317c2e90e3df90bbb0d3444f2feb2d97ee37eb1834adc03bd6f")
        pinned(ssl / "patched.sha256", "1b6da212f33adf4a9d8224c5d5cc0efca47c3d9bc17da4257efd40b5e314eea0")
        runtime = (pam / "refresh-runtime.sha256").read_text() + (ssl / "runtime.sha256").read_text()
        expected = [r["sha256"] + "  " + r["archive"] for r in changed if r["signer"] == "qa"]
        self.assertCountEqual(runtime.splitlines(), expected)
        kernel, = [r for r in changed if r["signer"] == "void"]
        self.assertEqual(kernel["archive"], "linux6.12-6.12.123_1.x86_64.xbps")
        sources = (ssl / "sources.sha256").read_text().splitlines()
        for suffix, key in (("", "sha256"), (".sig2", "sig2_sha256")):
            self.assertIn(kernel[key] + "  " + kernel["archive"] + suffix, sources)

    def test_disposable_update_policy(self):
        subprocess.run([sys.executable, "-IB", HERE / "refresh-04.py"], check=True)
        subprocess.run([sys.executable, "-IB", HERE / "complete-policy-04.py"], check=True)
        subprocess.run([sys.executable, "-IB", HERE / "release-binding-policy-04.py"], check=True)

    def test_scopes(self):
        self.assertEqual(len(self.rows), 449)
        self.assertEqual(len({r["archive"] for r in self.rows}), 449)
        self.assertEqual(Counter(r["signer"] for r in self.rows), {"qa": 14, "void": 435})
        for row in self.rows:
            self.assertRegex(row["archive"], r"^[A-Za-z0-9_+.~-]+-[0-9][A-Za-z0-9_+.~]*_[0-9]+\.(x86_64|noarch)\.xbps$")
            for k in ("sha256", "sig2_sha256"):
                self.assertRegex(row[k], "^[a-f0-9]{64}$")
        for profile, count, qa in (("cli", 102, 12), ("xfce", 445, 14), ("live", 71, 3)):
            selections = [r for r in self.rows if profile in r["profiles"].split(",")]
            versions = {r["archive"].rsplit(".", 2)[0] for r in selections}
            self.assertEqual(len({v.rsplit("-", 1)[0] for v in versions}), count)
            self.assertEqual(len(selections), count)
            self.assertEqual(sum(r["signer"] == "qa" for r in selections), qa)
            self.assertTrue({"glibc-2.41_4", "glibc-locales-2.41_4", "pam-libs-1.7.3_1", "linux6.12-6.12.120_1",
                             "openssl-3.5.10_1"} <= versions)
            self.assertFalse(any(v.startswith("fdk-aac-") for v in versions))
            if profile != "live":
                self.assertTrue({"pam-1.7.3_1", "grub-2.16_1",
                                 "grub-x86_64-efi-2.16_1", "juniper-base-files-0.146_5",
                                 "juniper-release-0.4_1"} <= versions)
            if profile == "xfce":
                self.assertTrue({"parole-4.20.0_1", "gst-libav-1.28.9_1",
                                 "gst-plugins-bad1-1.28.9_3"} <= versions)

    def test_live_pair_and_scope(self):
        self.assertIn("glibc-locales", verifier["LIVE_CORE"])
        self.assertEqual(len(verifier["live_rows"](self.rows)), 71)
        locales = next(r for r in self.rows if r["archive"].startswith("glibc-locales-"))
        self.assertEqual(locales["profiles"], "cli,xfce,live")
        for field, value in [("profiles", "cli,xfce"), ("signer", "void"),
                             ("archive", "glibc-locales-2.41_1.x86_64.xbps")]:
            changed = [dict(r, **{field: value}) if r is locales else r for r in self.rows]
            with self.assertRaisesRegex(ValueError, "live package"):
                verifier["live_rows"](changed)

    def test_qa_dispatch_has_no_legacy_fallback(self):
        script = HERE.parent / "scripts/build-installer"
        result = subprocess.run([script, "--candidate-0.4-qa", "cache", "repo", "iso"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("qa_snapshot", result.stderr)
        self.assertIn("output", result.stderr)

    @staticmethod
    def load_builder():
        sys.path.insert(0, str(HERE.parent / "scripts"))
        try:
            return runpy.run_path(str(HERE.parent / "scripts/build-installer-qa.py"))
        finally:
            sys.path.pop(0)

    def test_initrd_terminfo_matches_live_files(self):
        verify = self.load_builder()["verify_terminfo"]
        names = ("l/linux", "v/vt100", "v/vt102", "v/vt220")
        entries = {"usr/share/terminfo/" + n: n.encode() for n in names}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, data in entries.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(data)

            def read_member(command):
                return entries[command[-1]]

            with patch.object(subprocess, "check_output", side_effect=read_member):
                verify(root, "fixture")
                for name, data in entries.items():
                    with self.subTest(path=name):
                        entries[name] = b"changed"
                        with self.assertRaisesRegex(ValueError, name):
                            verify(root, "fixture")
                        entries[name] = data
                        (root / name).unlink()
                        with self.assertRaisesRegex(ValueError, name):
                            verify(root, "fixture")
                        (root / name).write_bytes(data)

    def test_live_inventory_rejects_wrong_hash_or_state(self):
        import plistlib
        builder = self.load_builder()
        live = verifier["live_rows"](self.rows)
        db = {"_XBPS_ALTERNATIVES_": {}}
        for row in live:
            version, arch, _ = row["archive"].rsplit(".", 2)
            db[version.rsplit("-", 1)[0]] = {
                "pkgver": version, "architecture": arch, "state": "unpacked", "filename-sha256": row["sha256"]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "var/db/xbps/pkgdb-0.38.plist"
            path.parent.mkdir(parents=True)
            path.write_bytes(plistlib.dumps(db))
            builder["live_inventory"](root, live)
            for key, value in [("filename-sha256", "0" * 64), ("state", "installed")]:
                changed = dict(db, glibc=dict(db["glibc"], **{key: value}))
                path.write_bytes(plistlib.dumps(changed))
                with self.assertRaisesRegex(ValueError, "live XBPS"):
                    builder["live_inventory"](root, live)

    def test_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "sample"
            digest = hashlib.sha256(b"reviewed").hexdigest()
            with self.assertRaises(ValueError):
                pinned(sample, digest)
            sample.write_bytes(b"reviewed")
            self.assertEqual(sample, pinned(sample, digest))
            link = sample.with_name("link")
            link.symlink_to(sample)
            with self.assertRaises(ValueError):
                pinned(link, digest)
            sample.write_bytes(b"different")
            with self.assertRaises(ValueError):
                pinned(sample, digest)

    def test_missing_and_unexpected_archive_fail_before_indexing(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            packages = directory / "packages"
            packages.mkdir()
            for row in self.rows:
                for suffix in ("", ".sig2"):
                    (packages / (row["archive"] + suffix)).touch()
            missing = packages / "glibc-locales-2.41_4.x86_64.xbps"
            missing.rename(directory / missing.name)
            with self.assertRaisesRegex(ValueError, "membership"):
                verifier["verify"](directory, directory)
            (directory / missing.name).rename(missing)
            (packages / "glibc-2.41_1.x86_64.xbps").touch()
            with self.assertRaisesRegex(ValueError, "membership"):
                verifier["verify"](directory, directory)


if __name__ == "__main__":
    unittest.main()
