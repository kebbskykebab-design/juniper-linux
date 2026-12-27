#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Record account and group names reserved by each offline XBPS transaction."""
import argparse
from functools import cache
import os
from pathlib import Path
import re
import subprocess
import tempfile


def install_archives(payload, profile):
    repositories = {payload / "seed", payload / "juniper"}
    packages = ["juniper-base-files", "juniper-release", *(payload / "roots").read_text().split()]
    if profile == "xfce":
        packages.append("juniper-desktop-xfce")
    with tempfile.TemporaryDirectory(prefix="juniper-install-plan-") as root:
        plan = subprocess.check_output([
            payload / "tools/usr/bin/xbps-install", "-n", "-r", root, "-i",
            "-R", payload / "seed", "-R", payload / "juniper", "-Uy", *packages,
        ], env={**os.environ, "LC_ALL": "C", "XBPS_ARCH": "x86_64"}, text=True)
    for row in plan.splitlines():
        package, _, _ = row.rsplit(maxsplit=2)
        version, action, arch, repo = package.split(maxsplit=3)
        archive = Path(repo) / f"{version}.{arch}.xbps"
        if action != "install" or archive.parent not in repositories or not archive.is_file():
            raise ValueError(f"Unexpected XBPS transaction row for {profile}: {row}")
        yield version, archive


@cache
def hook_names(archive):
    archive_env = {**os.environ, "LC_ALL": "C.UTF-8"}
    members = subprocess.check_output(["bsdtar", "-tf", archive], env=archive_env).splitlines()
    if b"./INSTALL" not in members:
        return set()
    hook = subprocess.check_output(["bsdtar", "-xOqf", archive, "./INSTALL"], env=archive_env, encoding="utf-8")
    names = set()
    # xbps-src writes these declarations into the package's INSTALL script.
    # Read the literal declarations without executing maintainer scripts.
    for declaration in re.finditer(r"(?m)^[ \t]*(?:export[ \t]+)?system_(?:accounts|groups)=", hook):
        value = re.match(r'"([a-zA-Z0-9_:.\s-]*)"[ \t]*$', hook[declaration.end():], re.M)
        if value is None:
            raise ValueError(f"Unsupported system account declaration in {archive.name}")
        names.update(token.split(":", 1)[0] for token in value[1].split())
    return names


def account_names(payload, profile):
    names = set()
    base = None
    for version, archive in install_archives(payload, profile):
        names.update(hook_names(archive))
        if version.startswith("juniper-base-files-"):
            base = archive
    if base is None:
        raise ValueError(f"Missing Juniper base files in {profile} transaction")
    for table in ("passwd", "group"):
        entries = subprocess.check_output(["bsdtar", "-xOqf", base, f"./etc/{table}"], text=True)
        names.update(line.split(":", 1)[0] for line in entries.splitlines())
    if not {"root", "wheel"} <= names or "" in names:
        raise ValueError(f"Invalid base account lists in {profile} transaction")
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("profile", choices=("cli", "xfce"))
    args = parser.parse_args()
    for profile in ("cli", "xfce") if args.profile == "xfce" else ("cli",):
        names = account_names(args.payload.resolve(), profile)
        (args.payload / f"account-names-{profile}").write_text("\n".join(sorted(names)) + "\n")


if __name__ == "__main__":
    main()
