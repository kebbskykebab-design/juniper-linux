#!/usr/bin/env python3
"""Compare the x86_64 glibc package and exercise replacement in disposable XBPS roots."""
import argparse
import io
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tarfile
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cache", type=Path, help="verified Milestone 1 cache")
parser.add_argument("repository", type=Path, help="Juniper snapshot containing the new pair")
parser.add_argument("--legacy", type=Path, help="also migrate an original Milestone 1 snapshot")
args = parser.parse_args()
repo = args.repository.resolve()
seed = (args.cache / "packages").resolve()
void = seed / "base-files-0.146_1.x86_64.xbps"
new, = repo.glob("juniper-base-files-*.xbps")
release = sorted(repo.glob("juniper-release-*.xbps"))[-1]


def entries(pkg):
    # libarchive reads both Void and Juniper archive compression formats.
    stream = subprocess.check_output(["bsdtar", "-cf", "-", "@" + str(pkg)])
    with tarfile.open(fileobj=io.BytesIO(stream)) as tar:
        return {m.name: (m.type, m.mode, m.uid, m.gid, m.linkname,
                         tar.extractfile(m).read() if m.isfile() else None) for m in tar}


original, current = entries(void), entries(new)
metadata = {"./INSTALL", "./REMOVE", "./props.plist", "./files.plist"}
changed = {"./etc/issue", "./usr/bin/lsb_release", "./usr/lib/os-release"}
omitted = {"./etc/profile.d/mozplugin.sh"}
added = {"./usr/share/licenses/juniper-base-files/COPYING"}
assert current.keys() - metadata - added == original.keys() - metadata - omitted
assert added <= current.keys()
for path in current.keys() - metadata - added:
    if path in changed:
        assert original[path][:-1] == current[path][:-1], path
    else:
        assert original[path] == current[path], path
for payload in (original, current):
    props = plistlib.loads(payload["./props.plist"][-1])
    if payload is original:
        configs = set(props["conf_files"])
    else:
        assert configs == set(props["conf_files"])
assert entries(release).keys() - metadata == {
    "./usr/share/juniper/version", "./usr/share/juniper/logo.txt",
    "./usr/share/juniper/package-revision"}
project = Path(__file__).resolve().parents[1]
assert current["./usr/lib/os-release"][-1] == (project / "rootfs/etc/os-release").read_bytes()

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    original_repo = work / "void"
    original_repo.mkdir()
    triggers, = seed.glob("xbps-triggers-*.xbps")
    for archive in (void, triggers):
        shutil.copyfile(archive, original_repo / archive.name)
    # A real reverse dependency must survive removal of its original provider.
    marker = work / "marker"
    marker.mkdir()
    (marker / "consumer-marker").touch()
    subprocess.run(["xbps-create", "-A", "noarch", "-n", "test-consumer-1_1",
                    "-s", "Replacement test", "-D", "base-files>=0.146_1", marker],
                   cwd=original_repo, check=True)
    subprocess.run(["xbps-rindex", "-a", *original_repo.glob("*.xbps")], check=True)
    old_sources = [("void", original_repo, "base-files-0.146_1", [])]
    if args.legacy:
        old_sources.append(("juniper", args.legacy.resolve(), "base-files-0.146_2", ["juniper-release"]))
    for name, old_repo, old_provider, packages in old_sources:
        root = work / ("root-" + name)
        root.mkdir()
        # Skip target maintainer scripts in these unprivileged, unpack-only roots.
        env = {**os.environ, "XBPS_TARGET_ARCH": "x86_64"}
        install = ["xbps-install", "-r", root, "-i", "-Uy"]
        subprocess.run([*install, "-R", old_repo, "-R", original_repo, old_provider, *packages,
                        "test-consumer"], env=env, check=True)
        query = ["xbps-query", "-r", root]
        assert subprocess.check_output([*query, "-p", "pkgver", "base-files"], text=True).strip() == old_provider
        if name == "juniper":
            old_release = subprocess.check_output([*query, "-p", "pkgver", "juniper-release"], text=True).strip()
            blocked = subprocess.run([*install, "-n", "-R", old_repo, "-R", repo, "-R", original_repo,
                                      old_release, "juniper-base-files"], env=env, capture_output=True, text=True)
            assert blocked.returncode != 0 and "CONFLICT" in blocked.stdout + blocked.stderr, blocked
        revisions = [root / "etc" / file for file in ("fstab", "passwd", "group", "issue")]
        modified = {}
        for path in revisions:
            modified[path] = path.read_bytes() + b"# local configuration\n"
            path.write_bytes(modified[path])
        subprocess.run([*install, "-R", repo, "-R", original_repo, "juniper-release"],
                       env=env, check=True)
        installed = subprocess.check_output([*query, "-l"], text=True)
        assert " base-files-" not in installed and " test-consumer-1_1 " in installed
        for path, content in modified.items():
            assert path.read_bytes() == content, path
        for path in ("/etc/os-release", "/usr/lib/os-release"):
            owner = subprocess.check_output([*query, "-o", path], text=True).splitlines()
            assert len(owner) == 1 and owner[0].startswith("juniper-base-files-"), owner
        assert (root / "etc/os-release").read_bytes() == current["./usr/lib/os-release"][-1]
        assert (root / "usr/share/juniper/logo.txt").read_bytes() == (project / "rootfs/usr/share/juniper/logo.txt").read_bytes()
        print(f"Passed {name} replacement with local configuration, owner and dependent checks.")
