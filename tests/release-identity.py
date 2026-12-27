#!/usr/bin/env python3
"""Check consistency of the Juniper release identity without sourcing shell files."""

import argparse
from pathlib import Path
import re
import shlex


REPO = Path(__file__).resolve().parents[1]
NUMERIC_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)+")
XBPS_RELEASE = re.compile(r"([0-9]+(?:\.[0-9]+)+)_([1-9][0-9]*)")


def selected_assignments(path, names):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if not sep or key not in names:
            continue
        if key in values:
            raise ValueError(f"{path.name}: duplicate {key}")
        words = shlex.split(value, comments=True, posix=True)
        if len(words) != 1:
            raise ValueError(f"{path.name}: expected one value for {key}")
        values[key] = words[0]
    if missing := names - values.keys():
        raise ValueError(f"{path.name}: missing {', '.join(sorted(missing))}")
    return values


def xbps_version(value):
    match = XBPS_RELEASE.fullmatch(value)
    if not match:
        raise ValueError(f"expected a numeric base-files version and revision, got {value!r}")
    version, revision = match.groups()
    parts = list(map(int, version.split(".")))
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts), int(revision)


def validate(root, expected, previous_base_files):
    canonical = (root / "rootfs/usr/share/juniper/version").read_text(encoding="utf-8").strip()
    if not NUMERIC_VERSION.fullmatch(canonical):
        raise ValueError("the canonical Juniper version is not a numeric release")
    if expected is not None and canonical != expected:
        raise ValueError(f"expected Juniper {expected}, found {canonical}")

    system = selected_assignments(root / "rootfs/etc/os-release",
                                  {"NAME", "PRETTY_NAME", "ID", "ID_LIKE", "VERSION", "VERSION_ID"})
    if (system["ID"] != "juniper" or system["NAME"] != "Juniper Linux"
            or "void" not in system["ID_LIKE"].split()):
        raise ValueError("os-release must identify Juniper Linux and keep Void compatibility metadata")
    if (system["VERSION_ID"] != canonical or system["VERSION"] != canonical
            or system["PRETTY_NAME"] != f"Juniper Linux {canonical}"):
        raise ValueError(f"os-release and the canonical Juniper version {canonical} differ")

    template = selected_assignments(root / "packages/base/juniper-release/template",
                                    {"pkgname", "version", "revision", "depends"})
    if template["pkgname"] != "juniper-release" or template["version"] != canonical:
        raise ValueError("the juniper-release template and canonical version differ")
    if not re.fullmatch(r"[1-9][0-9]*", template["revision"]):
        raise ValueError("juniper-release must have a positive numeric XBPS revision")

    base_name = selected_assignments(root / "packages/base/juniper-base-files/build", {"version"})["version"]
    base = xbps_version(base_name)
    if f"juniper-base-files>={base_name}" not in template["depends"].split():
        raise ValueError(f"juniper-release must require the current juniper-base-files {base_name}")
    if previous_base_files is not None and base <= xbps_version(previous_base_files):
        raise ValueError(f"juniper-base-files {base_name} must be newer than {previous_base_files}")
    return canonical


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO)
    parser.add_argument("--expect", metavar="VERSION", help="require the named candidate version")
    parser.add_argument("--previous-base-files", metavar="VERSION_REVISION",
                        help="require an XBPS base-files revision newer than the tested baseline")
    args = parser.parse_args()
    try:
        version = validate(args.root, args.expect, args.previous_base_files)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Release identity sources agree: Juniper Linux {version}")


if __name__ == "__main__":
    main()
