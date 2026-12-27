#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage only pinned upstream blobs in a disposable Juniper source root."""
import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

PIN = '1183ba140660ff38f736eddb31bc530c684f30fd'
MANIFEST_SHA = '6bfdc4354368b8b421fcd723ea9534d6d3b5ae35d25374b1f2cb3da40bd20151'
MANIFEST = 'bootstrap/void-base-files-stage.json'
PACKAGE_MANIFEST = 'packages/base/juniper-base-files/manifest'
TARGET_PREFIX = 'packages/base/juniper-base-files/files/'
SOURCE_PREFIX = 'srcpkgs/base-files/files/'
SHA = re.compile(r'[0-9a-f]{64}\Z')
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def digest(data):
    return hashlib.sha256(data).hexdigest()


def relative_path(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_./-]+', value):
        raise ValueError('invalid path characters')
    parts = PurePosixPath(value).parts
    if (str(PurePosixPath(value)) != value or not value.startswith(prefix)
            or not parts or any(part in ('..', '.', '/','.git') for part in parts)):
        raise ValueError(f'path outside approved hierarchy: {value!r}')
    return value


def parse_manifest(raw, expected_sha=MANIFEST_SHA, expected_pin=PIN, expected_count=11):
    if digest(raw) != expected_sha:
        raise ValueError('staging manifest digest mismatch')
    spec = json.loads(raw)
    if (spec.get('schema') != 1 or spec.get('source_commit') != expected_pin
            or not SHA.fullmatch(str(spec.get('package_manifest_sha256', '')))):
        raise ValueError('invalid schema, commit or package manifest digest')
    rows = spec.get('files')
    if not isinstance(rows, list) or len(rows) != expected_count:
        raise ValueError('wrong number of staged paths')
    sources, targets = set(), set()
    for row in rows:
        if set(row) != {'source', 'target', 'sha256', 'size', 'git_mode'}:
            raise ValueError('unexpected row fields')
        source = relative_path(row['source'], SOURCE_PREFIX)
        target = relative_path(row['target'], TARGET_PREFIX)
        if source in sources or target in targets or row['git_mode'] != '100644':
            raise ValueError('duplicate path or unexpected source mode')
        if (not SHA.fullmatch(str(row['sha256'])) or type(row['size']) is not int
                or not 0 < row['size'] <= 1024 * 1024):
            raise ValueError('invalid blob digest or size')
        sources.add(source)
        targets.add(target)
    return spec


def absolute_dir(path):
    """Open every component of an explicit absolute path, rejecting symlinks."""
    path = Path(path).absolute()
    if not path.is_absolute() or '..' in path.parts or path == Path('/'):
        raise ValueError('unsafe root directory')
    fd = os.open('/', DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return path, fd
    except BaseException:
        os.close(fd)
        raise


def parent_dir(root_fd, path, create=False):
    fd = os.dup(root_fd)
    try:
        for part in PurePosixPath(path).parts[:-1]:
            try:
                child = os.open(part, DIR_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    os.close(fd)
                    return None
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_regular(fd, name, maximum):
    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_size > maximum:
        raise ValueError(f'nonregular or oversized destination: {name}')
    f = os.open(name, FILE_FLAGS, dir_fd=fd)
    with os.fdopen(f, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size > maximum
                or (info.st_dev, info.st_ino) != (before.st_dev, before.st_ino)):
            raise ValueError(f'nonregular or oversized destination: {name}')
        data = stream.read(maximum + 1)
        if len(data) > maximum:
            raise ValueError(f'oversized destination: {name}')
        return data, stat.S_IMODE(info.st_mode)


def read_marker(root_fd, path):
    fd = parent_dir(root_fd, path)
    if fd is None:
        raise ValueError(f'not a prepared Juniper source root: missing {path}')
    try:
        return read_regular(fd, PurePosixPath(path).name, 128 * 1024)[0]
    finally:
        os.close(fd)


def git_read(repo, *args):
    # Fixed environment; no inherited Git redirects, replacements, credential helpers,
    # interactive prompts or protocols, including lazy remote fetch for partial clones.
    env = {'PATH': os.defpath, 'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0',
           'GIT_NO_LAZY_FETCH': '1', 'GIT_OPTIONAL_LOCKS': '0',
           'GIT_NO_REPLACE_OBJECTS': '1'}
    command = ['git', '-c', 'protocol.allow=never', '-c', 'credential.helper=',
               '-c', 'gc.auto=0', '--no-pager', '-C', str(repo), *args]
    try:
        return subprocess.run(command, env=env, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError('required local Git object/commit not available') from exc


def collect_blobs(repo, spec):
    pin = spec['source_commit']
    if git_read(repo, 'rev-parse', '--verify', 'HEAD^{commit}').strip().decode() != pin:
        raise ValueError('Void Git HEAD differs from exact requested pin')
    if git_read(repo, 'cat-file', '-t', pin).strip() != b'commit':
        raise ValueError('pinned Git object is not a commit')
    blobs = []
    for row in spec['files']:
        source = row['source']
        entry = git_read(repo, 'ls-tree', '--full-tree', pin, '--', source).decode().splitlines()
        if (len(entry) != 1 or not entry[0].startswith(f"{row['git_mode']} blob ")
                or entry[0].split('\t', 1)[-1] != source):
            raise ValueError(f'wrong upstream Git entry: {source}')
        data = git_read(repo, 'cat-file', 'blob', f'{pin}:{source}')
        if len(data) != row['size'] or digest(data) != row['sha256']:
            raise ValueError(f'upstream blob size/hash mismatch: {source}')
        blobs.append((row, data))
    return blobs


def existing_matches(fd, row):
    try:
        data, mode = read_regular(fd, PurePosixPath(row['target']).name, row['size'])
    except FileNotFoundError:
        return False
    if mode != 0o644 or len(data) != row['size'] or digest(data) != row['sha256']:
        raise ValueError(f"existing target differs; not overwritten: {row['target']}")
    return True


def preflight(root_fd, blobs):
    missing = []
    for row, data in blobs:
        fd = parent_dir(root_fd, row['target'])
        if fd is None:
            missing.append((row, data))
            continue
        try:
            if not existing_matches(fd, row):
                missing.append((row, data))
        finally:
            os.close(fd)
    return missing


def stage_new(root_fd, row, data):
    fd = parent_dir(root_fd, row['target'], create=True)
    name = PurePosixPath(row['target']).name
    temp = None
    try:
        if existing_matches(fd, row):
            return False
        candidate = '.juniper-stage-' + secrets.token_hex(16)
        with os.fdopen(os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                               os.O_NOFOLLOW, 0o600, dir_fd=fd), 'wb') as stream:
            temp = candidate
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        try:
            # Atomic publication of our temporary file, with no overwrite.
            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except FileExistsError:
            if existing_matches(fd, row):
                return False
            raise
        return True
    finally:
        if temp is not None:
            os.unlink(temp, dir_fd=fd)
        os.close(fd)


def check_target_location(path):
    target = Path(path).absolute()
    forbidden = tuple(Path(p) for p in (
        '/etc', '/usr', '/boot', '/proc', '/sys', '/dev', '/run',
        '/lib', '/lib64', '/bin', '/sbin'))
    if target == Path('/') or any(p == target or p in target.parents for p in forbidden):
        raise ValueError('system directory is not a disposable source root')
    return target


def run(void_tree, target_root, verify_only):
    target_root = check_target_location(target_root)
    repo, repo_fd = absolute_dir(void_tree)
    try:
        target, root_fd = absolute_dir(target_root)
        try:
            if (repo == target or repo in target.parents or target in repo.parents
                    or os.path.samestat(os.fstat(repo_fd), os.fstat(root_fd))):
                raise ValueError('Void and disposable Juniper trees must be separate')
            spec = parse_manifest(read_marker(root_fd, MANIFEST))
            if digest(read_marker(root_fd, PACKAGE_MANIFEST)) != spec['package_manifest_sha256']:
                raise ValueError('Juniper package manifest differs from reviewed baseline')
            # All inputs and all existing destinations must pass before any write.
            blobs = collect_blobs(repo, spec)
            missing = preflight(root_fd, blobs)
            if verify_only:
                return len(blobs), len(missing), 0
            staged = sum(stage_new(root_fd, row, data) for row, data in missing)
            if preflight(root_fd, blobs):
                raise ValueError('incomplete staging after writes')
            return len(blobs), len(missing), staged
        finally:
            os.close(root_fd)
    finally:
        os.close(repo_fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--void-tree', type=Path, required=True)
    parser.add_argument('--target-root', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify-only', action='store_true')
    mode.add_argument('--stage', action='store_true', help='write verified missing files only')
    args = parser.parse_args(argv)
    try:
        total, missing, staged = run(args.void_tree, args.target_root, args.verify_only)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'staging refused: {exc}', file=sys.stderr)
        return 1
    print(f'Verified {total} source blobs; initially missing {missing}; staged {staged}.')
    print('Local preparation only. Downstream redistribution rights and release readiness remain unresolved.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
