#!/usr/bin/env python3
"""Verify the frozen DSA-6693-1 source chain and the exact native production files.

This is archival verification. The pinned release was admitted on 2026-12-13.
This command cannot establish freshness of any current package index.
"""
import argparse
import hashlib
import lzma
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

RECIPE = Path(__file__).resolve().parents[1] / "packages/base/juniper-installed-glibc"
VERSION = "2.41-12+deb13u6"
DELTA = f"glibc_{VERSION}.debian.tar.xz"
ORIG = "glibc_2.41.orig.tar.xz"
PINS = {
    DELTA: "04dbed3792de0b90cef921e4c52720f62b1706703943dc3883d8249ecc2bf1e0",
    ORIG: "f24aa441021121a79266f0d75242706cab8843a47901fefe74527491807f1998",
    f"glibc_{VERSION}.dsc": "9d517f8d3de5e02723cae4a72cecb6716c12124650a1a5b64512cea6b5193bb3",
}
SIGNERS = ["05AB90340C0C5E797F44A8C8254CF3B5AEC0A8F0", "5E04A1E3223A19A20706E20F9904613D4CCE68C6"]
STABLE = "git-updates.diff"
EXTRA = "any/local-CVE-2026-136270-fix.patch"


def require(condition, label):
    if not condition:
        raise ValueError(f"Unverified glibc source: {label}")


def pin(path, digest):
    require(path.is_file() and not path.is_symlink(), path)
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, path)
    return path


def verify_index(source, keyring):
    pin(keyring, "37160e46d6c858bd54fd3b4a59182cdf2649d48add01edb0d75392c40b0da569")
    release = pin(source / "InRelease", "897967626bb7c7c9c41f55e9a97a6d6e03541134b3d3527afb2ab28671a32392")
    result = subprocess.run(["gpgv", "--keyring", keyring.resolve(), "--status-fd", "2",
                             "--output", "-", release], check=True, capture_output=True)
    signatures = sorted(line.split()[-1] for line in result.stderr.decode().splitlines()
                        if line.startswith("[GNUPG:] VALIDSIG "))
    require(signatures == SIGNERS and not re.search(b"EXPKEYSIG|EXPSIG|BADSIG|REVKEYSIG|ERRSIG", result.stderr),
            "Debian security archive signatures")
    signed = result.stdout.decode()
    require("Codename: trixie-security\n" in signed and
            "Valid-Until: Sat, 19 Dec 2026 15:52:40 UTC\n" in signed, "archive scope")
    index_hash = "ea1ce9a136211e37e3ab7f792f7946ee5e7360aa4a19bc430e171d0f6e8b0406"
    index = pin(source / "Sources.xz", index_hash)
    require(re.search(rf"^ {index_hash} +{index.stat().st_size} main/source/Sources.xz$",
                      signed.split("\nSHA256:\n")[1], re.M), "Sources.xz")
    records = lzma.decompress(index.read_bytes()).decode().split("\n\n")
    [record] = [r for r in records if r.startswith("Package: glibc\n") and f"\nVersion: {VERSION}\n" in r]
    for name, digest in PINS.items():
        path = pin(source / name, digest)
        require(f" {digest} {path.stat().st_size} {name}\n" in record + "\n", name)


def chunks(delta, names):
    selected = []
    for block in delta.split(b"diff --git a/")[1:]:
        name = block.split(b" b/", 1)[0].decode()
        if name in names:
            require(block.startswith(f"{name} b/{name}\n".encode()), name)
            selected.append(b"diff --git a/" + block)
    return b"".join(selected)


def compare(source, native, work):
    manifest = pin(RECIPE / "production.sha256", "b2c8e638e9a1d739ae74eb6bd8925d379e10f2ef011e821cfe86eb72f0b71d0b")
    files = {path: h for h, path in (line.split() for line in manifest.read_text().splitlines())}
    require(len(files) == 10, "production file set")
    with tarfile.open(source / DELTA) as patches:
        def read(name):
            return patches.extractfile("debian/patches/" + name).read()

        series = [line.partition("#")[0].strip() for line in read("series").decode().splitlines()]
        relevant = [line.split()[0] for line in series if line and
                    any(name.encode() in read(line.split()[0]) for name in files)]
        require(relevant == [STABLE, EXTRA], relevant)
        stable, extra = read(STABLE), read(EXTRA)
    with tarfile.open(source / ORIG, "r|xz") as archive:
        for member in archive:
            name = member.name.removeprefix("glibc-2.41/")
            if name in files:
                require(member.isreg() and member.name == "glibc-2.41/" + name, name)
                (work / name).parent.mkdir(exist_ok=True, parents=True)
                with (work / name).open("xb") as out:
                    out.write(archive.extractfile(member).read())
    local = pin(RECIPE / "dsa-6693.patch", "6c02d6f7cdfa9bc5e2f82d7a9e0097af5b1521422b397c61b0abc8805e13e209")
    require(local.read_bytes() == chunks(stable, {"iconvdata/uhc.c"}) + chunks(extra, files),
            "native DSA patch")
    cmd = ["patch", "-s", "--batch", "--fuzz=0", "-p1", "-d", work]
    for delta in (stable, extra):
        subprocess.run([*cmd, "--forward"], input=chunks(delta, files), check=True)
    for name, digest in files.items():
        pin(work / name, digest)
        pin(native / name, digest)
        require((native / name).read_bytes() == (work / name).read_bytes(), name)
    prior = pin(RECIPE / "stable-security.patch", "13764a99d3c634dff9bedb8223b10d55a34b3110103b683d7f03857c986c5238")
    subprocess.run([*cmd, "--reverse", "--dry-run"], input=prior.read_bytes(), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="frozen signed index and source archives")
    parser.add_argument("keyring", type=Path, help="pinned Debian archive public keyring")
    parser.add_argument("native", type=Path, help="prepared native glibc-2.41 source directory")
    args = parser.parse_args()
    verify_index(args.archive, args.keyring)
    with tempfile.TemporaryDirectory() as work:
        compare(args.archive, args.native, Path(work))
    print("DSA-6693-1: two Debian signatures, three source archives, ten exact native files and six prior changes verified.")


if __name__ == "__main__":
    main()
