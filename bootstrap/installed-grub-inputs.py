#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Seal or unpack the exact offline installed-GRUB inputs; never downloads."""

import argparse
import hashlib
import re
import shutil
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "packages/base/juniper-installed-grub"
HASH = re.compile(r"[0-9a-f]{64}")
LOCK_LINE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._+-]*)")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def exact_files(recipe):
    expected = {}
    for name, prefix in (("sources.sha256", ""), ("toolchain.sha256", "void/")):
        lines = (recipe / name).read_text(encoding="ascii").splitlines()
        if not lines:
            raise ValueError(f"empty lock {name}")
        for line in lines:
            match = LOCK_LINE.fullmatch(line)
            if not match:
                raise ValueError(f"invalid line in {name}")
            sha, filename = match.groups()
            member = prefix + filename
            if member in expected:
                raise ValueError(f"duplicate input: {member}")
            expected[member] = sha
    return dict(sorted(expected.items()))


def source(input_dir, member):
    path = input_dir / member
    if path.is_symlink() or not path.is_file() or path.parent.is_symlink():
        raise ValueError(f"expected a regular input: {member}")
    return path


def seal(args, expected):
    if args.inputs.is_symlink() or not args.inputs.is_dir():
        raise ValueError("input directory must be a real directory")
    verified = []
    for name, sha in expected.items():
        path = source(args.inputs, name)
        if digest(path) != sha:
            raise ValueError(f"input digest mismatch: {name}")
        verified.append((name, path))
    with tarfile.open(args.archive, mode="x", format=tarfile.USTAR_FORMAT) as archive:
        for name, path in verified:
            info = tarfile.TarInfo(name)
            info.size = path.stat().st_size
            info.mode = 0o644
            with path.open("rb") as stream:
                archive.addfile(info, stream)
    print(f"Sealed {len(expected)} locked files. SHA-256: {digest(args.archive)}")


def unpack(args, expected):
    if args.archive.is_symlink() or not args.archive.is_file():
        raise ValueError("archive must be a regular file")
    if not HASH.fullmatch(args.sha256) or digest(args.archive) != args.sha256:
        raise ValueError("archive digest mismatch")
    args.output.mkdir(mode=0o700)
    seen = set()
    with tarfile.open(args.archive, mode="r:") as archive:
        for entry in archive:
            name = entry.name
            if not entry.isfile() or name not in expected or name in seen:
                raise ValueError(f"invalid archive member: {name}")
            seen.add(name)
            path = args.output / name
            path.parent.mkdir(mode=0o700, exist_ok=True)
            with archive.extractfile(entry) as stream, path.open("xb") as output:
                shutil.copyfileobj(stream, output)
            if digest(path) != expected[name]:
                raise ValueError(f"unpacked input digest mismatch: {name}")
    if missing := expected.keys() - seen:
        raise ValueError("missing inputs: " + ", ".join(sorted(missing)))
    print(f"Verified {len(seen)} locked files against the recipe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", type=Path, default=RECIPE, help="directory with the two reviewed SHA-256 locks")
    sub = parser.add_subparsers(required=True)
    make = sub.add_parser("seal")
    make.add_argument("inputs", type=Path)
    make.add_argument("archive", type=Path)
    make.set_defaults(run=seal)
    extract = sub.add_parser("unpack")
    extract.add_argument("archive", type=Path)
    extract.add_argument("output", type=Path)
    extract.add_argument("--sha256", required=True, help="archive hash from the independently reviewed manifest")
    extract.set_defaults(run=unpack)
    args = parser.parse_args()
    try:
        args.run(args, exact_files(args.recipe))
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
