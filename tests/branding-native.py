#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline, unprivileged XBPS checks of the data packages with synthetic dependencies."""
import argparse
import errno
import hashlib
import os
from pathlib import Path
import plistlib
import re
import subprocess as sp
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
BUILDER = PROJECT / "packages/juniper-release/build"
WALLPAPERS = PROJECT / "packages/base/juniper-wallpapers/files"
NAMES = ("juniper", "meadows", "mountain", "old-growth", "winter")
ART = Path("usr/share/backgrounds/juniper")
DESKTOP = "juniper-desktop-xfce"
BRANDING = "juniper-branding"
PFETCH = "juniper-pfetch"
PHOTOS = "juniper-wallpapers"
DB = Path("var/db/xbps/pkgdb-0.38.plist")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def terminal(command, env):
    master, slave = os.openpty()
    try:
        try:
            sp.run(command, env=env, stdout=slave, stderr=sp.PIPE, check=True, timeout=15)
        finally:
            os.close(slave)
        data = bytearray()
        try:
            while chunk := os.read(master, 8192):
                data.extend(chunk)
        except OSError as exc:
            if exc.errno != errno.EIO:
                raise
        return bytes(data).replace(b"\r", b"")
    finally:
        os.close(master)


def pfetch(root, env):
    native = root / "usr/bin/pfetch"
    require(digest(native) == "58e2b0905e3e24168673ca94a423219d5fea7e74f787332baf0566d646812c03", "patched reader")
    require((root / "usr/libexec/juniper/pfetch").resolve(strict=True) == native, "compatibility link")
    require((root / "usr/share/licenses/juniper-pfetch/LICENSE").read_bytes() ==
            (PROJECT / "packages/base/juniper-pfetch/UPSTREAM-LICENSE").read_bytes(), "MIT notice")
    require(sp.check_output([native, "--version"], env=env).strip() == b"pfetch 1.11.0", "version")
    share = root / "usr/share/juniper"
    art = (share / "logo-small.txt").read_bytes()
    color = (share / "logo-pfetch.txt").read_bytes()
    require(b"\x1b[34mo\x1b[32m" in color and re.sub(rb"\x1b\[3.m", b"", color) == art, "berry palette")

    # Redirect just the two system data paths in a separate executable.
    # Never edit the installed file or read the host distribution ID as Juniper.
    test = root / "probe"
    test.mkdir()
    release = test / "os-release"
    release.write_bytes((PROJECT / "rootfs/etc/os-release").read_bytes())
    reader = test / "pfetch"
    reader.write_text(native.read_text().replace("/etc/os-release", str(release))
                      .replace("/usr/share/juniper/", str(share) + "/"))
    reader.chmod(0o755)
    home = root / "home/test"
    home.mkdir(parents=True, exist_ok=True)
    env = dict(env, PATH=f"{test}:{env['PATH']}", HOME=str(home), TERM="xterm-256color",
               USER="stale-user", HOSTNAME="stale-host")
    before = sorted(home.rglob("*"))

    def pipe(**settings):
        return sp.check_output(["pfetch"], env=dict(env, **settings), timeout=15)

    tty = terminal(["pfetch"], env)
    plain = pipe()
    pretty, = [line.split(b"=", 1)[1].strip(b'"') for line in release.read_bytes().splitlines()
               if line.startswith(b"PRETTY_NAME=")]
    require(color in tty and b"\x1b[34mo\x1b[32m" in tty, "plain pfetch on PTY")
    require(plain.startswith(art) and b"\x1b" not in plain and b"os: " + pretty in plain and
            b"stale-user" not in plain and b"stale-host" not in plain, "plain pfetch in pipe")
    require(art not in pipe(PF_INFO="os") and b"os: test" in pipe(PF_OS="test"), "field overrides")
    for setting in ({"TERM": "dumb"}, {"NO_COLOR": ""}, {"PF_COLOR": "0"}):
        output = terminal(["pfetch"], dict(env, **setting))
        require(art in output and b"\x1b" not in output, "uncolored terminal")
    custom = test / "personal"
    custom.write_text("personal artwork\n")
    source = test / "settings"
    source.write_text('PF_INFO=ascii\nPF_CUSTOM_ASCII="$HOME/../../probe/personal"\n')
    for setting in ({"PF_CUSTOM_ASCII": str(custom)}, {"PF_SOURCE": str(source)}):
        output = pipe(**setting)
        require(b"personal artwork" in output and art not in output, "personal override")
    for setting in ({"PF_CUSTOM_ASCII": ""}, {"PF_ASCII": "void"}, {"PF_SOURCE": ""}):
        require(art not in pipe(**setting), "explicit upstream selection")
    require(b"_______" in pipe(PF_ASCII="void", PF_INFO="ascii"), "Void art override")
    release.write_text('ID=other\nID_LIKE=juniper\nPRETTY_NAME="Other Linux"\n')
    require(art not in pipe(), "foreign system")
    require(sorted(home.rglob("*")) == before, "home contents changed")


class Packages:
    def __init__(self, work, sources):
        self.work = work
        self.env = {"PATH": os.environ["PATH"], "LC_ALL": "C", "TZ": "UTC", "HOME": str(work),
                    "SOURCE_DATE_EPOCH": "1738454400", "XBPS_ARCH": "x86_64"}
        self.new = work / "packages"
        self.old = work / "old"
        self.stock = work / "stock"
        for feed in (self.old, self.new, self.stock):
            feed.mkdir()
        for name in (PHOTOS, "juniper-release", BRANDING, DESKTOP, PFETCH):
            self.run(BUILDER, "3", name, sources, cwd=self.new)
        # Fill only unrelated dependencies with tiny, script-free local fixtures.
        self.fake(self.new, "juniper-base-files-0.146_5")
        deps = self.run("bash", "-ec", 'source "$1"; echo "$depends"', "test",
                        PROJECT / "packages/base" / DESKTOP / "template").split()
        for dep in deps:
            name, version = dep.split(">=")
            if name != BRANDING:
                self.fake(self.new, f"{name}-{version}_1")
        self.fake(self.stock, "pfetch-0.6.0_2", ["usr/bin/pfetch"])
        self.fake(self.old, "juniper-branding-0.1_6")
        self.fake(self.old, "juniper-pfetch-1.11.0_3", ["usr/bin/juniper-pfetch", "usr/libexec/juniper/pfetch"])
        self.fake(self.old, "juniper-desktop-xfce-0.1_3", [ART / f"{n}.jpg" for n in NAMES])
        for feed in (self.old, self.new, self.stock):
            self.run("xbps-rindex", "-a", *sorted(feed.glob("*.xbps")))

    def run(self, *args, cwd=None, reject=None):
        proc = sp.run(args, cwd=cwd or self.work, env=self.env, stdin=sp.DEVNULL,
                      capture_output=True, timeout=45, text=True, umask=0o022)
        if reject:
            require(proc.returncode and reject in (proc.stdout + proc.stderr).lower(),
                    f"expected {reject} from {args[0]} {proc.stdout} {proc.stderr}")
        else:
            require(proc.returncode == 0, f"{args[0]} {proc.stdout} {proc.stderr}")
        return proc.stdout

    def fake(self, feed, pkgver, files=None):
        tree = self.work / pkgver
        for name in files or ["usr/share/example/" + pkgver]:
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic previous contents\n")
        self.run("xbps-create", "-n", pkgver, "-s", "Synthetic dependency", "-A", "noarch", tree, cwd=feed)

    def install(self, root, feed, *names, reject=None):
        root.mkdir(exist_ok=True)
        self.run("xbps-install", "-i", "-r", root, "-R", feed, "-y", *names, reject=reject)

    def check(self, root, desktop):
        db = plistlib.loads((root / DB).read_bytes())
        require(db[PHOTOS]["architecture"] == "noarch" and not db[PHOTOS].get("run_depends"), "data dependencies")
        require(db[PHOTOS]["license"] == "CC-BY-4.0", "artwork license")
        require((DESKTOP in db) == desktop and ("xfce4" in db) == desktop, "profile")
        if not desktop:
            require(set(db) == {"_XBPS_ALTERNATIVES_", "juniper-base-files", "juniper-release",
                                BRANDING, PFETCH, PHOTOS}, "unexpected CLI dependency")
        require({p.stem for p in (root / ART).glob("*.jpg")} == set(NAMES), "photo membership")
        for name in NAMES:
            relative = ART / f"{name}.jpg"
            require(digest(root / relative) == digest(WALLPAPERS / relative.name), f"bytes of {name}")
        notice = root / "usr/share/licenses" / PHOTOS
        require(digest(notice / "ARTWORK-NOTICE") == digest(WALLPAPERS / "ARTWORK-NOTICE"), "attribution")
        require(digest(notice / "CC-BY-4.0.txt") == digest(PROJECT / "LICENSES/CC-BY-4.0.txt"), "license")
        for file, owner in [("/usr/bin/pfetch", PFETCH)] + [(f"/{ART}/{n}.jpg", PHOTOS) for n in NAMES]:
            lines = self.run("xbps-query", "-i", "-r", root, "-o", file).splitlines()
            require(len(lines) == 1 and lines[0].startswith(db[owner]["pkgver"] + ": "), f"ownership {file} {lines}")
        pfetch(root, self.env)

    def exercise(self):
        require({BRANDING, PFETCH} <= set((PROJECT / "bootstrap/roots").read_text().split()), "common roots")
        for desktop in (False, True):
            root = self.work / ("xfce" if desktop else "cli")
            names = [BRANDING, PFETCH] + ([DESKTOP] if desktop else [])
            self.install(root, self.new, *names)
            self.check(root, desktop)
            upgrade = self.work / ("upgrade-" + root.name)
            self.install(upgrade, self.old, *names)
            config = upgrade / "home/test/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
            config.parent.mkdir(parents=True)
            config.write_text("existing custom background")
            if desktop:
                self.install(upgrade, self.new, PHOTOS, reject="conflict")
            self.install(upgrade, self.new, "-u")
            self.check(upgrade, desktop)
            require(config.read_text() == "existing custom background", "changed user settings")
            print(f"{root.name} fixtures passed fresh install, upgrade, ownership, photos, native reader and overrides")
        root = self.work / "other"
        self.install(root, self.stock, "pfetch")
        before = (root / DB).read_bytes()
        self.install(root, self.new, PFETCH, reject="conflict")
        require((root / DB).read_bytes() == before and
                (root / "usr/bin/pfetch").read_text() == "synthetic previous contents\n", "stock package changed")
        print("Rejected conflicting stock owner without replacement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, help="directory with the pinned Pfetch archive")
    args = parser.parse_args()
    require(os.geteuid() != 0, "use an unprivileged user")
    with tempfile.TemporaryDirectory(prefix="branding-xbps-") as directory:
        Packages(Path(directory).resolve(), args.sources.resolve(strict=True)).exercise()
