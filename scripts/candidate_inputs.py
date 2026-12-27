#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the frozen 0.4 QA package set and resolve three empty roots, offline."""

import argparse
from collections import Counter
import csv
import hashlib
import os
from pathlib import Path
import plistlib
import runpy
import shutil
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
LOCK = PROJECT / "bootstrap/candidate-0.4-qa.tsv"
LOCK_SHA = "574c6d0db8166d56f1f84fdbea6029bf03d941d0744abaeef787467a7d9a1398"
REFRESH = PROJECT / "bootstrap/refresh-0.4-qa.tsv"
REFRESH_SHA = "440855ad0133512152bb40d6654a2728e898b270c0ae781af492180b6ce50477"
REFRESH_KEY = "cd:58:65:6c:29:a0:87:25:c7:d0:d9:1f:71:fe:4a:e2.plist"
REFRESH_KEY_SHA = "464151d72562739dff80c290522f84153a39c5b7081ddf8b8ec5584a915181db"
REFRESH_PUBLIC_SHA = "8fec856eea2c388d39102805574e3f055662c7faad8767773a01a2b7e0a94012"
MAINTENANCE = PROJECT / "bootstrap/maintenance-0.4-qa.tsv"
MAINTENANCE_SHA = "c995180a3bc3becb37f45dc80983ad2c8483a56f403be7f2285e0a95ed3cafd4"
MAINTENANCE_KEY = "b5:bf:77:57:58:07:81:ec:23:c5:a4:51:22:de:93:44.plist"
MAINTENANCE_KEY_SHA = "174ba399ea7317c4bfa2dd43482d24b9136755d1265c9286dfc49d8fea8f2762"
MAINTENANCE_PUBLIC_SHA = "10c6ef63624c820722255742b99aba2d87ee76c39ffadbd27b2963c191b86ea5"
COMPONENTS = PROJECT / "bootstrap/components-0.4-qa.tsv"
COMPONENTS_SHA = "a786b0966cc92d6842f315ef98080a7db396f77c565e40cc3990f43429119c30"
COMPONENTS_KEY = "a1:60:c5:27:c8:ec:a1:1d:9b:96:c8:d1:ed:5e:12:dc.plist"
COMPONENTS_KEY_SHA = "f406c845a00461272c50bd3bf43b4d9892369f5dcd183cab2f7ab5a4a576b159"
COMPONENTS_PUBLIC_SHA = "11aaf3769b21220f0921c1df8ea283a5c761aebcc999ca22f518f2ee5542bf7f"
STATIC = "xbps-static-static-0.60.4_1.x86_64-musl.tar.xz"
QA_SHA = "ed54bc34a6acc77cf26d3ee5d2f0219a0c2dc13eed7a574bedc3256319af4203"
QA = "d4:52:f3:03:2e:cd:28:6c:76:ad:c7:4d:65:a1:6a:68.plist"
VOID = "60:ae:0c:d6:f0:95:17:80:bc:93:46:7a:89:af:a3:2d.plist"
SIGNERS = {
    "void": "82245eb3db6b89e2bc93a8a308d2cd06557aaf62c638eab5d9672de0a05612ee",
    "qa": "1ff3bc4b3aa33fdb1b75885efde9058017da522c51586b635a015f66b77667c0",
}
LIVE_CORE = """base-files bash coreutils grep sed gawk findutils dialog eudev linux6.12 dracut
dosfstools e2fsprogs util-linux kmod squashfs-tools xbps tar diffutils procps-ng which
glibc-locales""".split()
# Keep the resolver and the staged live build on one root list.
LIVE = [*LIVE_CORE, "runit-void", "ncurses-base"]
LIVE_QA = {"glibc-2.41_4.x86_64.xbps", "glibc-locales-2.41_4.x86_64.xbps",
           "pam-libs-1.7.3_1.x86_64.xbps"}


def require(ok, label):
    if not ok:
        raise ValueError(f"Candidate input rejected: {label}")


def pinned(path, digest):
    require(path.is_file() and not path.is_symlink(), path)
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, path)
    return path


def refresh_rows(rows):
    # This separate QA fixture replaces six archives and re-signs every QA package.
    with pinned(REFRESH, REFRESH_SHA).open() as stream:
        delta = list(csv.DictReader(stream, delimiter="\t"))

    def name(row):
        return row["archive"].rsplit("-", 1)[0]

    changes = {(name(row), row["profiles"]): row for row in delta}
    require(len(changes) == len(delta) == 18, "refresh entries")
    result = []
    replaced = set()
    for old in rows:
        key = name(old)
        # The live and installed runit-void packages have distinct revisions.
        current = changes.pop((key, old["profiles"]), old)
        require(old["profiles"] == current["profiles"], "refresh profile")
        if old["sha256"] != current["sha256"]:
            replaced.add(key)
        elif old["signer"] == "qa":
            require(current["archive"] == old["archive"] and
                    current["sig2_sha256"] != old["sig2_sha256"], "refresh QA signature")
        result.append(current)
    require(not changes and replaced == {"linux6.12", "libcrypto3", "libssl3", "openssl", "pam", "pam-libs"},
            "refresh membership")
    require(Counter(r["signer"] for r in result) == {"void": 432, "qa": 17}, "refresh signers")
    return result


def maintenance_rows(rows):
    """Apply the second QA delta strictly to the first refresh, preserving the old fixture."""
    with pinned(MAINTENANCE, MAINTENANCE_SHA).open() as stream:
        delta = list(csv.DictReader(stream, delimiter="\t"))

    def identity(row):
        return row["archive"].rsplit("-", 1)[0], row["profiles"]

    changes = {identity(row): row for row in delta}
    require(len(changes) == len(delta) == 48, "maintenance entries")
    result = []
    replaced = 0
    for old in rows:
        key = identity(old)
        current = changes.pop(key, old)
        if current["sha256"] != old["sha256"]:
            replaced += 1
        elif old["signer"] == "qa":
            require(current["archive"] == old["archive"] and
                    current["sig2_sha256"] != old["sig2_sha256"], "maintenance QA signature")
        result.append(current)
    # The new shadow package requires libsubid on both installed profiles.
    require(replaced == 31 and set(changes) == {("libsubid", "cli,xfce")}, "maintenance membership")
    result.extend(changes.values())
    require(Counter(r["signer"] for r in result) == {"void": 431, "qa": 19}, "maintenance signers")
    return result


def components_rows(rows):
    """Update 33 packages in the maintenance set and rotate the disposable QA key."""
    with pinned(COMPONENTS, COMPONENTS_SHA).open() as stream:
        delta = list(csv.DictReader(stream, delimiter="\t"))
    changes = {(r["archive"].rsplit("-", 1)[0], r["profiles"]): r for r in delta}
    require(len(changes) == len(delta) == 52, "component entries")
    result = []
    replaced = 0
    for old in rows:
        key = old["archive"].rsplit("-", 1)[0], old["profiles"]
        current = changes.pop(key, old)
        require(current["profiles"] == old["profiles"], "component profile")
        if old["signer"] == "qa":
            require(current["archive"] == old["archive"] and current["sha256"] == old["sha256"]
                    and current["signer"] == "qa" and current["sig2_sha256"] != old["sig2_sha256"],
                    "component QA signature")
        elif current["sha256"] != old["sha256"]:
            replaced += 1
        result.append(current)
    require(not changes and replaced == 33, "component membership")
    require(Counter(r["signer"] for r in result) == {"void": 421, "qa": 29}, "component signers")
    return result


def qa_key(*, refresh=False, maintenance=False, components=False):
    require(sum((refresh, maintenance, components)) <= 1, "choose one QA fixture")
    if components:
        return COMPONENTS_KEY, COMPONENTS_KEY_SHA, COMPONENTS_PUBLIC_SHA
    if maintenance:
        return MAINTENANCE_KEY, MAINTENANCE_KEY_SHA, MAINTENANCE_PUBLIC_SHA
    if refresh:
        return REFRESH_KEY, REFRESH_KEY_SHA, REFRESH_PUBLIC_SHA
    return QA, QA_SHA, SIGNERS["qa"]


def live_rows(rows, *, refresh=False):
    live = [r for r in rows if "live" in r["profiles"].split(",")]
    expected = LIVE_QA
    if refresh:
        expected = (LIVE_QA - {"pam-libs-1.7.3_1.x86_64.xbps"}) | {
            "pam-libs-1.7.4_1.x86_64.xbps", "openssl-3.5.10_2.x86_64.xbps",
            "libssl3-3.5.10_2.x86_64.xbps", "libcrypto3-3.5.10_2.x86_64.xbps"}
    require(len(live) == 71 and {r["archive"] for r in live if r["signer"] == "qa"} == expected,
            "live package count or QA pair")
    return live


def verify(inputs, target, *, refresh=False, maintenance=False, components=False):
    pinned(LOCK, LOCK_SHA)
    pinned(PROJECT / "bootstrap/roots", "737c443d1ced44b74b5d3daffb8f4f18674e856ee12c55e132c55d9be522ad88")
    with LOCK.open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    qa, qa_sha, public_sha = qa_key(refresh=refresh, maintenance=maintenance, components=components)
    if refresh or maintenance or components:
        rows = refresh_rows(rows)
    if maintenance or components:
        rows = maintenance_rows(rows)
    if components:
        rows = components_rows(rows)
    live_rows(rows, refresh=refresh or maintenance or components)
    packages = inputs / "packages"
    require(not packages.is_symlink() and packages.is_dir(), packages)
    names = {row["archive"] for row in rows}
    require(len(rows) == len(names) == (450 if maintenance or components else 449), "archive count")
    require({p.name for p in packages.iterdir()} == names | {n + ".sig2" for n in names}, "membership")
    require({p.name for p in inputs.iterdir()} == {"packages", qa, STATIC}, "top-level inputs")
    static = pinned(inputs / STATIC, "603b3c55e9cabd5af79b461b929b14e1556a443c97b5714d188681c2172d9e28")
    trust = pinned(inputs / qa, qa_sha)
    tools = target / "tools"
    tools.mkdir()
    subprocess.run(["bsdtar", "-xf", static, "-C", tools], check=True)
    for signer, path in (("void", tools / "var/db/xbps/keys" / VOID), ("qa", trust)):
        public = target / (signer + ".pem")
        public.write_bytes(plistlib.loads(path.read_bytes())["public-key"])
        pinned(public, public_sha if signer == "qa" else SIGNERS[signer])
    for row in rows:
        name = row["archive"]
        archive = pinned(packages / name, row["sha256"])
        sig = pinned(packages / (name + ".sig2"), row["sig2_sha256"])
        public = target / (row["signer"] + ".pem")
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", sig, archive],
                       check=True, stdout=subprocess.DEVNULL)
    print(f"Verified {len(rows)} signed archives under {dict(Counter(r['signer'] for r in rows))}")
    return rows


def stage(inputs, work, rows):
    packages = inputs / "packages"
    shutil.copyfile(PROJECT / "bootstrap/roots", work / "roots")
    tools = work / "tools/usr/bin"
    plans = {p: {} for p in ("cli", "xfce", "live")}
    for directory in ("seed", "juniper", "live"):
        (work / directory).mkdir()
    # Temporary local indexes are recreated only after independent verification.
    # No key or index from a live machine participates in the transaction.
    for row in rows:
        name = row["archive"]
        repo = "seed" if row["signer"] == "void" else "juniper"
        for profile in row["profiles"].split(","):
            path = work / ("live" if profile == "live" else repo) / name
            plans[profile][name] = path
            if not path.exists():
                subprocess.run(["cp", "--reflink=auto", "--", packages / name, path], check=True)
                pinned(path, row["sha256"])
                path.chmod(0o600)
    for directory in ("seed", "juniper", "live"):
        subprocess.run([tools / "xbps-rindex", "-a", *sorted((work / directory).glob("*.xbps"))],
                       check=True, stdout=subprocess.DEVNULL)
    return plans


def resolve(inputs, work, rows, *, maintenance=False):
    verify_plans(work, stage(inputs, work, rows), maintenance=maintenance)


def verify_plans(work, plans, *, maintenance=False):
    tools = work / "tools/usr/bin"
    script = PROJECT / "scripts/stage-account-names.py"
    resolver = runpy.run_path(str(script))["install_archives"]
    extra = 1 if maintenance else 0
    for profile, count in (("cli", 102 + extra), ("xfce", 445 + extra), ("live", 71)):
        if profile == "live":
            root = work / "live-root"
            root.mkdir()
            plan = subprocess.check_output([tools / "xbps-install", "-n", "-r", root, "-i",
                                            "-R", work / "live", "-Uy", *LIVE], text=True)
            selected = []
            for line in plan.splitlines():
                version, action, arch, repo = line.rsplit(maxsplit=2)[0].split(maxsplit=3)
                require(action == "install", line)
                selected.append(Path(repo) / f"{version}.{arch}.xbps")
        else:
            selected = [archive for _, archive in resolver(work, profile)]
        expected = set(plans[profile].values())
        require(len(selected) == len(expected) == count and set(selected) == expected,
                f"{profile} {len(selected)} actions, differences {set(selected) ^ expected}")
        digest = hashlib.sha256("".join(n + "\n" for n in sorted(plans[profile])).encode()).hexdigest()
        print(f"{profile}: {count} exact install actions, sorted archive names SHA256 {digest}")
    subprocess.run(["python3", "-B", script, work, "xfce"], check=True)
    for profile in ("cli", "xfce"):
        names = (work / f"account-names-{profile}").read_text().splitlines()
        require({"wheel", "root"} <= set(names), profile)
        print(f"{profile}: {len(names)} reserved account and group names")


def offline():
    require({line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]}
            == {"lo"} and len(Path("/proc/net/route").read_text().splitlines()) <= 1, "network isolation")
    os.environ.update(LC_ALL="C", XBPS_ARCH="x86_64", TZ="UTC")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    fixtures = parser.add_mutually_exclusive_group()
    fixtures.add_argument("--refresh", action="store_true")
    fixtures.add_argument("--maintenance", action="store_true")
    fixtures.add_argument("--components", action="store_true")
    args = parser.parse_args()
    offline()
    with tempfile.TemporaryDirectory(prefix="juniper-04-") as directory:
        work = Path(directory).resolve()
        source = args.inputs.resolve(strict=True)
        print(f"QA manifest SHA256 {LOCK_SHA}")
        if args.refresh:
            print("QA refresh delta SHA256", REFRESH_SHA)
        if args.maintenance:
            print("QA maintenance delta SHA256", MAINTENANCE_SHA)
        if args.components:
            print("QA components delta SHA256", COMPONENTS_SHA)
        rows = verify(source, work, refresh=args.refresh, maintenance=args.maintenance, components=args.components)
        resolve(source, work, rows, maintenance=args.maintenance or args.components)


if __name__ == "__main__":
    main()
