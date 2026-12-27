#!/usr/bin/env python3
"""Check installer staging against disposable copies of a test repository."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cache", type=Path)
parser.add_argument("repository", type=Path, help="test repository from clean-room-build")
parser.add_argument("iso", type=Path, help="pinned upstream live ISO")
args = parser.parse_args()
project = Path(__file__).resolve().parents[1]


def stage(output):
    return subprocess.run([project / "scripts/stage-install-payload", args.cache, repo, args.iso, output, "cli"],
                          capture_output=True, text=True)


with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    repo = work / "repo"
    for folder in ("r1", "keys"):
        (repo / folder).mkdir(parents=True)
        for file in (args.repository / folder).iterdir():
            if folder == "r1":
                allowed = file.name == "x86_64-repodata" or file.name.endswith((".xbps", ".xbps.sig2"))
            else:
                allowed = re.fullmatch(r"(?:[0-9a-f]{2}:){15}[0-9a-f]{2}\.plist", file.name)
            if allowed and file.is_file() and not file.is_symlink():
                shutil.copyfile(file, repo / folder / file.name)

    for folder, staged, expected in (
        ("r1", "juniper", "Expected only regular snapshot files"),
        ("keys", "keys", "Expected a single regular XBPS public-key plist"),
    ):
        sentinel = repo / folder / "unlisted.txt"
        sentinel.write_text("Synthetic extra file for installer staging regression\n")
        output = work / ("payload-" + folder)
        result = stage(output)
        assert result.returncode and expected in result.stderr, result.stderr
        assert not (output / staged / sentinel.name).exists()
        sentinel.unlink()
        print(f"Rejected an unlisted file in {folder} before staging it.")

    key, = (repo / "keys").iterdir()
    wrong_name = key.with_name("00:" * 15 + "00.plist")
    key.rename(wrong_name)
    result = stage(work / "wrong-fingerprint")
    assert result.returncode and "does not match the repository fingerprint" in result.stderr, result.stderr
    wrong_name.rename(key)
    print("Rejected a public key stored under a different XBPS fingerprint.")

    signature = next((repo / "r1").glob("*.sig2"))
    original = signature.read_bytes()
    signature.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    result = stage(work / "invalid-signature")
    assert result.returncode and "Verification failure" in result.stdout, result.stderr
    print("Rejected a package whose detached signature was altered.")
