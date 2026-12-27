#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the exact XBPS package bytes from two staged release payloads."""

import argparse
import hashlib
import json
from pathlib import Path


def package_digests(directory):
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError(f"expected a real package directory: {directory}")
    result = {}
    for path in sorted(directory.glob("*.xbps")):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular package file: {path}")
        with path.open("rb") as stream:
            result[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if not result:
        raise ValueError(f"no XBPS packages in {directory}")
    return result


def compare(installer, upgrade):
    missing = sorted(installer.keys() - upgrade.keys())
    unexpected = sorted(upgrade.keys() - installer.keys())
    changed = {name: {"installer_sha256": installer[name], "upgrade_sha256": upgrade[name]}
               for name in sorted(installer.keys() & upgrade.keys())
               if installer[name] != upgrade[name]}
    return {"passed": not (missing or unexpected or changed),
            "installer_count": len(installer), "upgrade_count": len(upgrade),
            "missing_from_upgrade": missing, "unexpected_in_upgrade": unexpected,
            "changed": changed, "identical_count": len(installer) - len(missing) - len(changed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path, nargs="+", help="installer package directories (seed and Juniper)")
    parser.add_argument("upgrade", type=Path, help="complete corresponding upgrade XBPS payload directory")
    args = parser.parse_args()
    directories = (*args.installer, args.upgrade)
    if len({directory.resolve() for directory in directories}) != len(directories):
        parser.error("package directories must be distinct")
    try:
        installer = {}
        for directory in args.installer:
            staged = package_digests(directory)
            duplicates = sorted(installer.keys() & staged.keys())
            if duplicates:
                raise ValueError(f"duplicate installer archive names: {', '.join(duplicates)}")
            installer.update(staged)
        result = compare(installer, package_digests(args.upgrade))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
