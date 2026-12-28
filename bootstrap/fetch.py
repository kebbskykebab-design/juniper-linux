#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Populate or verify an offline builder input directory."""
import argparse
import concurrent.futures
import contextlib
import hashlib
import os
from pathlib import Path
import plistlib
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MIRROR = "https://repo-default.voidlinux.org"
TOOLS = "xbps-static-static-0.60.4_1.x86_64-musl.tar.xz"
TOOLS_HASH = "603b3c55e9cabd5af79b461b929b14e1556a443c97b5714d188681c2172d9e28"
KEY = "60:ae:0c:d6:f0:95:17:80:bc:93:46:7a:89:af:a3:2d.plist"
DIGEST = re.compile(r"[0-9a-f]{64}")
PACKAGE = re.compile(r"(?:bootstrap/)?[A-Za-z0-9][A-Za-z0-9._+~-]*\.(?:x86_64|noarch)\.xbps")
SOURCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~-]*")
DIR_FLAGS = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC


def lock_entries(locks):
    """Validate all selected locks before cache or network I/O."""
    entries = {}
    for lock in locks:
        lines = lock.read_text().splitlines()
        if not lines:
            raise ValueError(f"Empty lock: {lock}")
        for line in lines:
            fields = line.split()
            if len(fields) != 2 or not DIGEST.fullmatch(fields[0]) or not PACKAGE.fullmatch(fields[1]):
                raise ValueError(f"Invalid lock row in {lock}: {line!r}")
            digest, relative = fields
            name = relative.rsplit("/", 1)[-1]
            if name in entries and entries[name] != (digest, relative):
                raise ValueError(f"Conflicting locked basename: {name}")
            entries[name] = (digest, relative)
    return list(entries.values())


def pfetch_source():
    recipe = HERE.parent / "packages/base/juniper-pfetch/template"
    values = {}
    for line in recipe.read_text().splitlines():
        key, _, value = line.partition("=")
        if key in {"distfiles", "checksum"}:
            values[key], = shlex.split(value)
    url, name = values["distfiles"].rsplit(">", 1)
    if not SOURCE.fullmatch(name) or not DIGEST.fullmatch(values["checksum"]):
        raise ValueError("Invalid locked pfetch source name or digest")
    if not url.startswith("https://"):
        raise ValueError("Expected HTTPS pfetch source")
    return url, name, values["checksum"]


@contextlib.contextmanager
def directory(parent, name, create):
    if create:
        try:
            os.mkdir(name, dir_fd=parent)
        except FileExistsError:
            pass
    fd = os.open(name, DIR_FLAGS, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextlib.contextmanager
def cache_directory(path, create):
    path = Path(path)
    if ".." in path.parts:
        raise ValueError("Cache path must not contain '..'")
    with contextlib.ExitStack() as stack:
        root = os.open("/" if path.is_absolute() else ".", DIR_FLAGS)
        stack.callback(os.close, root)
        for part in path.parts[1:] if path.is_absolute() else path.parts:
            root = stack.enter_context(directory(root, part, create))
        yield root


def open_regular(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=parent)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError(f"Not a regular cache file: {name}")
    return fd


def procfd(fd):
    return f"/proc/self/fd/{fd}"


def verify(fd, digest):
    """Verify an open regular descriptor or a legacy caller's file path."""
    if not isinstance(fd, int):
        path = Path(fd)
        with cache_directory(path.parent, False) as parent:
            opened = open_regular(parent, path.name)
            try:
                verify(opened, digest)
            finally:
                os.close(opened)
        return
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise ValueError("Not a regular cache file")
    # Reopen the already-validated descriptor, not the user-controlled path.
    with open(procfd(fd), "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("SHA-256 mismatch")


def acquire(parent, name, url, validate, verify_only):
    """Return a checked regular descriptor; do not overwrite existing entries."""
    try:
        fd = open_regular(parent, name)
    except FileNotFoundError:
        if verify_only:
            raise
        tmp = ".fetch-" + secrets.token_hex(16)
        tempfd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=parent)
        try:
            subprocess.run(["curl", "--proto", "=https", "--proto-redir", "=https", "-fsSL",
                            "--retry", "3", "-o", procfd(tempfd), url],
                           check=True, pass_fds=(tempfd,))
            validate(tempfd)
            try:
                os.link(tmp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            except FileExistsError:
                pass
        finally:
            os.close(tempfd)
            os.unlink(tmp, dir_fd=parent)
        fd = open_regular(parent, name)
    try:
        validate(fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


def populate(cache, mirror, locks, verify_only=False):
    entries = lock_entries(locks)
    source_url, source_name, source_digest = pfetch_source()
    with cache_directory(cache, not verify_only) as root:
        tools = acquire(root, TOOLS, f"{MIRROR}/static/{TOOLS}",
                        lambda fd: verify(fd, TOOLS_HASH), verify_only)
        try:
            key = plistlib.loads(subprocess.check_output(
                ["bsdtar", "xOf", procfd(tools), f"./var/db/xbps/keys/{KEY}"],
                pass_fds=(tools,)))["public-key"]
        finally:
            os.close(tools)
        with directory(root, "packages", not verify_only) as packages, tempfile.NamedTemporaryFile() as pem:
            pem.write(key)
            pem.flush()

            def package(entry):
                digest, relative = entry
                name = relative.rsplit("/", 1)[-1]
                url = f"{mirror.rstrip('/')}/{relative}"
                archive = acquire(packages, name, url, lambda fd: verify(fd, digest), verify_only)
                try:
                    def signature(sig):
                        subprocess.run(["openssl", "dgst", "-sha256", "-verify", pem.name,
                                        "-signature", procfd(sig), procfd(archive)],
                                       stdout=subprocess.DEVNULL, check=True, pass_fds=(sig, archive))

                    sig = acquire(packages, name + ".sig2", url + ".sig2", signature, verify_only)
                    os.close(sig)
                    verify(archive, digest)
                finally:
                    os.close(archive)

            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                list(pool.map(package, entries))
        with directory(root, "sources", not verify_only) as sources:
            fd = acquire(sources, source_name, source_url,
                         lambda fd: verify(fd, source_digest), verify_only)
            os.close(fd)
    print(f"Verified {len(entries)} locked x86_64 bootstrap archives and Void signatures.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--mirror", default=MIRROR + "/current")
    parser.add_argument("--xfce", action="store_true", help="include the optional desktop closure")
    parser.add_argument("--test-kernel", action="store_true", help="include the second kernel for upgrade tests")
    parser.add_argument("--build-root", action="store_true", help="fetch the xbps-src build root instead of image inputs")
    parser.add_argument("--verify-only", action="store_true", help="verify existing cache; no downloads or cache writes")
    args = parser.parse_args()
    required = ("bsdtar", "openssl") if args.verify_only else ("curl", "bsdtar", "openssl")
    missing = [tool for tool in required if not shutil.which(tool)]
    if missing:
        parser.exit(1, f"fetch.py: missing tools: {', '.join(missing)}\n")
    if args.build_root and (args.xfce or args.test_kernel):
        parser.error("--build-root selects a separate build root lock")
    locks = [HERE / ("build-root-x86_64.sha256" if args.build_root else "x86_64.sha256")]
    if args.xfce:
        locks.append(HERE / "xfce-x86_64.sha256")
    if args.test_kernel:
        locks.append(HERE.parent / "tests/kernel-x86_64.sha256")
    try:
        populate(args.cache, args.mirror, locks, args.verify_only)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"fetch.py: {error}\n")
