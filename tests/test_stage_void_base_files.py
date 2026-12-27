#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic tests; no system targets, network, or package builds."""
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/stage-void-base-files.py'
loader = importlib.util.spec_from_file_location('stage_void', SCRIPT)
stage = importlib.util.module_from_spec(loader)
loader.loader.exec_module(stage)


class StageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'void'
        self.repo.mkdir()
        self.target = self.root / 'juniper'
        self.target.mkdir()
        self.data = b'upstream fixture\n'
        self.source = stage.SOURCE_PREFIX + 'fixture'
        self.dest = stage.TARGET_PREFIX + 'etc/fixture'
        src = self.repo / self.source
        src.parent.mkdir(parents=True)
        src.write_bytes(self.data)
        src.chmod(0o644)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        subprocess.run(['git', '-C', str(self.repo), 'add', '--', self.source], check=True)
        subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=Fixture',
                        '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false',
                        'commit', '-qm', 'fixture'], check=True)
        self.pin = stage.git_read(self.repo, 'rev-parse', 'HEAD').decode().strip()
        self.row = {'source':self.source, 'target':self.dest, 'sha256':stage.digest(self.data),
                    'size':len(self.data), 'git_mode':'100644'}
        pkg = self.target / stage.PACKAGE_MANIFEST
        pkg.parent.mkdir(parents=True)
        pkg.write_text('644 etc/fixture\n')
        self.spec = {'schema':1, 'source_commit':self.pin,
                     'package_manifest_sha256':stage.digest(pkg.read_bytes()), 'files':[self.row]}
        self.write_spec()

    def write_spec(self):
        self.raw = (json.dumps(self.spec) + '\n').encode()
        marker = self.target / stage.MANIFEST
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(self.raw)

    def parse(self, raw):
        return self.original_parse(raw, stage.digest(self.raw), self.pin, len(self.spec['files']))

    def run_fixture(self, verify=True):
        self.original_parse = stage.parse_manifest
        with patch.object(stage, 'parse_manifest', side_effect=self.parse):
            return stage.run(self.repo, self.target, verify)

    def make_target(self, data=None):
        p = self.target / self.dest
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.data if data is None else data)
        p.chmod(0o644)
        return p

    def test_verify_only_and_idempotent_stage(self):
        self.assertEqual(self.run_fixture(), (1, 1, 0))
        self.assertFalse((self.target / self.dest).exists())
        self.assertEqual(self.run_fixture(False), (1, 1, 1))
        self.assertEqual((self.target / self.dest).read_bytes(), self.data)
        self.assertEqual(self.run_fixture(False), (1, 0, 0))

    def test_wrong_git_pin(self):
        wrong = dict(self.spec, source_commit='0'*40)
        with self.assertRaisesRegex(ValueError, 'HEAD differs'):
            stage.collect_blobs(self.repo, wrong)

    def test_wrong_hash_refuses_before_writes(self):
        self.row['sha256'] = '0'*64
        self.write_spec()
        with self.assertRaisesRegex(ValueError, 'size/hash mismatch'):
            self.run_fixture(False)
        self.assertFalse((self.target / self.dest).exists())

    def test_second_input_failure_leaves_first_missing(self):
        bad = dict(self.row, source=stage.SOURCE_PREFIX+'missing', target=stage.TARGET_PREFIX+'etc/missing')
        self.spec['files'].append(bad)
        self.write_spec()
        with self.assertRaisesRegex(ValueError, 'upstream Git entry'):
            self.run_fixture(False)
        self.assertFalse((self.target / self.dest).exists())

    def test_target_existing_mismatched_no_overwrite(self):
        p = self.make_target(b'user data')
        with self.assertRaisesRegex(ValueError, 'not overwritten'):
            self.run_fixture(False)
        self.assertEqual(p.read_bytes(), b'user data')

    def test_target_existing_wrong_mode(self):
        p = self.make_target()
        p.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'not overwritten'):
            self.run_fixture(False)
        self.assertEqual(p.stat().st_mode & 0o777, 0o755)

    def test_destination_file_symlink(self):
        outside = self.root/'outside'
        outside.write_bytes(self.data)
        p = self.target/self.dest
        p.parent.mkdir(parents=True)
        p.symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            self.run_fixture(False)
        self.assertTrue(p.is_symlink())
        self.assertEqual(outside.read_bytes(), self.data)

    def test_destination_parent_symlink(self):
        outside = self.root/'outside'
        outside.mkdir()
        p = (self.target/self.dest).parent
        p.parent.mkdir(parents=True)
        p.symlink_to(outside, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            self.run_fixture(False)
        self.assertFalse((outside/'fixture').exists())

    def test_root_symlink_rejected(self):
        alias = self.root/'alias'
        alias.symlink_to(self.target, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            stage.run(self.repo, alias, False)
        self.assertFalse((self.target/self.dest).exists())

    def test_nonregular_destination(self):
        p = self.target/self.dest
        p.parent.mkdir(parents=True)
        os.mkfifo(p)
        with self.assertRaisesRegex(ValueError, 'nonregular'):
            self.run_fixture(False)
        self.assertFalse(p.is_file())

    def test_system_target_path_rejected(self):
        for path in ('/', '/etc', '/etc/Juniper', '/usr/local/share', '/boot', '/dev/shm/source'):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, 'system directory'):
                    stage.check_target_location(path)

    def test_wrong_target_marker(self):
        (self.target/stage.PACKAGE_MANIFEST).write_text('different manifest')
        with self.assertRaisesRegex(ValueError, 'package manifest differs'):
            self.run_fixture(False)
        self.assertFalse((self.target/self.dest).exists())

    def test_tampered_staging_manifest(self):
        marker = self.target/stage.MANIFEST
        marker.write_bytes(self.raw+b' ')
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            self.run_fixture(False)
        self.assertFalse((self.target/self.dest).exists())

    def test_unsafe_paths(self):
        for path in ('/etc/passwd', stage.TARGET_PREFIX+'../escape',
                     stage.TARGET_PREFIX+'x//y', stage.TARGET_PREFIX+'x\\y',
                     stage.TARGET_PREFIX+'.git/config', 'tools/escape'):
            with self.subTest(path=path):
                self.row['target'] = path
                raw = json.dumps(self.spec).encode()
                with self.assertRaises(ValueError):
                    stage.parse_manifest(raw, stage.digest(raw), self.pin, 1)

    def test_duplicate_paths(self):
        self.spec['files'].append(dict(self.row))
        raw = json.dumps(self.spec).encode()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            stage.parse_manifest(raw, stage.digest(raw), self.pin, 2)


if __name__ == '__main__':
    unittest.main()
