#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Populate an offline builder input directory. Existing cache entries are verified."""
import argparse
import concurrent.futures
import hashlib
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MIRROR = "https://repo-default.voidlinux.org"
TOOLS = "xbps-static-static-0.60.4_1.x86_64-musl.tar.xz"
TOOLS_HASH = "603b3c55e9cabd5af79b461b929b14e1556a443c97b5714d188681c2172d9e28"
KEY = "60:ae:0c:d6:f0:95:17:80:bc:93:46:7a:89:af:a3:2d.plist"


def verify(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {path}")


def fetch(url, path, validate):
    if path.exists():
        validate(path)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
        subprocess.run(["curl", "--proto", "=https", "--proto-redir", "=https", "-fsSL",
                        "--retry", "3", "-o", tmp.name, url], check=True)
        validate(Path(tmp.name))
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            validate(path)


def populate(cache, mirror, locks):
    cache.mkdir(parents=True, exist_ok=True)
    tools = cache / TOOLS
    fetch(f"{MIRROR}/static/{TOOLS}", tools, lambda p: verify(p, TOOLS_HASH))
    key = plistlib.loads(subprocess.check_output(
        ["bsdtar", "xOf", tools, f"./var/db/xbps/keys/{KEY}"]))["public-key"]
    packages = cache / "packages"
    packages.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile() as pem:
        pem.write(key)
        pem.flush()

        def package(line):
            digest, relative = line.split()
            name = Path(relative).name
            archive = packages / name
            url = f"{mirror.rstrip('/')}/{relative}"
            fetch(url, archive, lambda p: verify(p, digest))

            def signature(sig):
                subprocess.run(["openssl", "dgst", "-sha256", "-verify", pem.name,
                                "-signature", sig, archive], stdout=subprocess.DEVNULL, check=True)

            fetch(url + ".sig2", packages / (name + ".sig2"), signature)

        lines = [line for lock in locks for line in lock.read_text().splitlines()]
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(package, lines))
    print(f"Verified {len(lines)} locked x86_64 bootstrap archives and Void signatures.")


def pfetch_source():
    recipe = HERE.parent / "packages/base/juniper-pfetch/template"
    values = {}
    for line in recipe.read_text().splitlines():
        key, _, value = line.partition("=")
        if key in {"distfiles", "checksum"}:
            values[key], = shlex.split(value)
    url, name = values["distfiles"].rsplit(">", 1)
    if not name or Path(name).name != name:
        raise ValueError(f"Invalid source archive name: {name!r}")
    return url, name, values["checksum"]


def fetch_pfetch_source(cache):
    url, name, digest = pfetch_source()
    sources = cache / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    fetch(url, sources / name, lambda p: verify(p, digest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--mirror", default=MIRROR + "/current")
    parser.add_argument("--xfce", action="store_true", help="include the optional desktop closure")
    parser.add_argument("--test-kernel", action="store_true", help="include the second kernel for upgrade tests")
    parser.add_argument("--build-root", action="store_true", help="fetch the xbps-src build root instead of image inputs")
    args = parser.parse_args()
    missing = [tool for tool in ("curl", "bsdtar", "openssl") if not shutil.which(tool)]
    if missing:
        parser.exit(1, f"fetch.py: missing tools: {', '.join(missing)}\n")
    if args.build_root and (args.xfce or args.test_kernel):
        parser.error("--build-root selects a separate build root lock")
    locks = [HERE / ("build-root-x86_64.sha256" if args.build_root else "x86_64.sha256")]
    if args.xfce:
        locks.append(HERE / "xfce-x86_64.sha256")
    if args.test_kernel:
        locks.append(HERE.parent / "tests/kernel-x86_64.sha256")
    populate(args.cache, args.mirror, locks)
    fetch_pfetch_source(args.cache)
