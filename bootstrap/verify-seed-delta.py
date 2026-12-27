#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a reviewed Void package delta and render standalone installer seed locks."""
import argparse
import json
from pathlib import Path
import plistlib
import re
import subprocess

from fetch import HERE, KEY, TOOLS, TOOLS_HASH, verify


LOCKS = ("x86_64.sha256", "xfce-x86_64.sha256")
DIGEST = re.compile(r"[0-9a-f]{64}")
PKGVER = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]*-[A-Za-z0-9][A-Za-z0-9.+_]*")


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular file: {path.name}")
    return path


def read_locks():
    return {name: {file: digest for digest, file in
                   (line.split() for line in (HERE / name).read_text().splitlines())}
            for name in LOCKS}


def verify_delta(cache, manifest):
    locks = read_locks()
    if (not isinstance(manifest, dict) or manifest.get("schema") != 1 or manifest.get("static_xbps_sha256") != TOOLS_HASH
            or manifest.get("void_xbps_fingerprint") != KEY.removesuffix(".plist")):
        raise ValueError("seed delta does not match the pinned Void authority")
    rows = manifest["packages"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty or invalid seed delta")
    tools = regular(cache / TOOLS)
    verify(tools, TOOLS_HASH)
    plist = subprocess.check_output(["bsdtar", "-xOqf", tools, f"./var/db/xbps/keys/{KEY}"])
    public_key = plistlib.loads(plist)["public-key"]
    seen = set()
    for row in rows:
        lock = row["lock"]
        if lock not in locks:
            raise ValueError(f"unknown seed lock: {lock}")
        before, after = row["replaced"], row["pkgver"]
        if not PKGVER.fullmatch(before) or not PKGVER.fullmatch(after):
            raise ValueError("invalid package version in seed delta")
        old = f"{before}.x86_64.xbps"
        new = f"{after}.x86_64.xbps"
        if (row["archive"] != new or before.rsplit("-", 1)[0] != after.rsplit("-", 1)[0]
                or (lock, old) in seen or new in locks[lock]
                or locks[lock].get(old) != row["baseline_sha256"]):
            raise ValueError(f"seed replacement does not match the original lock: {old}")
        seen.add((lock, old))
        for key in ("sha256", "signature_sha256"):
            if not DIGEST.fullmatch(row[key]):
                raise ValueError(f"invalid {key}: {new}")
        package = regular(cache / "packages" / new)
        signature = regular(package.with_name(new + ".sig2"))
        verify(package, row["sha256"])
        verify(signature, row["signature_sha256"])
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", "/dev/stdin",
                        "-signature", signature, package], input=public_key, check=True,
                       stdout=subprocess.DEVNULL)
        props = plistlib.loads(subprocess.check_output(["bsdtar", "-xOqf", package, "./props.plist"]))
        if (props["architecture"] != "x86_64" or props["pkgver"] != after
                or props["pkgname"] != after.rsplit("-", 1)[0]
                or props.get("license") != row["license"]
                or props.get("source-revisions") != row["source-revisions"]):
            raise ValueError(f"unexpected signed package metadata: {new}")
        del locks[lock][old]
        locks[lock][new] = row["sha256"]
    return locks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="new directory for verified seed locks")
    args = parser.parse_args()
    try:
        manifest = json.loads(regular(args.manifest).read_text())
        locks = verify_delta(args.cache, manifest)
        args.output.mkdir(mode=0o700)
        for name, contents in locks.items():
            with (args.output / name).open("x") as stream:
                for archive, digest in sorted(contents.items()):
                    stream.write(f"{digest}  {archive}\n")
        print(f"Verified {len(manifest['packages'])} signed Void replacements")
    except (KeyError, TypeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
