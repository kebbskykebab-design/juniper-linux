#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""List release package evidence from XBPS archives or an exported package database."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess


def package_record(props):
    return {
        "package": props["pkgver"],
        "license_metadata": props.get("license"),
        "source_package": props.get("sourcepkg"),
        "source_revisions": props.get("source-revisions"),
    }


def archive_inventory(path):
    with path.open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    props = plistlib.loads(subprocess.check_output(["bsdtar", "-xOqf", path, "./props.plist"]))
    members = subprocess.check_output(["bsdtar", "-tf", path], env={**os.environ, "LC_ALL": "C.UTF-8"},
                                      encoding="utf-8").splitlines()
    notices = []
    for member in members:
        if member.endswith("/"):
            continue
        name = Path(member).name
        if member.startswith("./usr/share/licenses/") or re.fullmatch(
            r"(?:licen[cs]e|copying|notice|copyright)(?:[._-].*)?", name, re.IGNORECASE,
        ):
            notices.append(member.removeprefix("."))
    return {
        "archive": path.name,
        "sha256": digest,
        **package_record(props),
        "notice_paths": sorted(notices),
    }


def installed_inventory(path):
    database = plistlib.loads(path.read_bytes())
    return [
        {"name": name, "architecture": props["architecture"], **package_record(props)}
        for name, props in sorted(database.items()) if name != "_XBPS_ALTERNATIVES_"
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="*", help="directories containing XBPS archives")
    parser.add_argument("--pkgdb", type=Path, help="exported XBPS pkgdb-0.38.plist")
    args = parser.parse_args()
    if bool(args.directories) == bool(args.pkgdb):
        parser.error("provide XBPS archive directories or --pkgdb")
    if args.pkgdb:
        if args.pkgdb.is_symlink() or not args.pkgdb.is_file():
            parser.error("expected a regular package database file")
        print(json.dumps(installed_inventory(args.pkgdb), indent=2))
        return

    archives = []
    for directory in args.directories:
        packages = sorted(directory.glob("*.xbps"))
        if not packages or any(path.is_symlink() or not path.is_file() for path in packages):
            parser.error(f"expected regular XBPS archives in {directory}")
        archives.extend(archive_inventory(path) for path in packages)
    print(json.dumps(archives, indent=2))


if __name__ == "__main__":
    main()
