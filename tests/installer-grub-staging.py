#!/usr/bin/env python3
"""Exercise installer GRUB pairing with disposable signed XBPS snapshots."""
import argparse
import filecmp
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


project = Path(__file__).resolve().parents[1]
xbps_env = {**os.environ, "XBPS_ARCH": "x86_64", "LC_ALL": "C"}
legacy_base = "grub-2.12_3.x86_64.xbps"
legacy_efi = "grub-x86_64-efi-2.12_2.x86_64.xbps"
new_base = "grub-2.16_1.x86_64.xbps"
new_efi = "grub-x86_64-efi-2.16_1.x86_64.xbps"


def signed_snapshot(repo, archives, tools, key):
    snapshot = repo / "r1"
    snapshot.mkdir(parents=True)
    for archive in archives:
        assert archive.is_file() and not archive.is_symlink(), archive
        shutil.copyfile(archive, snapshot / archive.name)
    packages = sorted(snapshot.glob("*.xbps"))
    rindex = tools / "xbps-rindex"
    signer = [rindex, "--privkey", key]
    subprocess.run([rindex, "-a", *packages], env=xbps_env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([*signer, "--signedby", "Juniper GRUB staging test", "--sign", snapshot],
                   env=xbps_env, check=True, stdout=subprocess.DEVNULL)
    for package in packages:
        subprocess.run([*signer, "--sign-pkg", package], env=xbps_env, check=True, stdout=subprocess.DEVNULL)
    listing = subprocess.check_output(
        [tools / "xbps-query", "-i", f"--repository={snapshot}", "-vL"], env=xbps_env, text=True,
    )
    fingerprint, = re.findall(r"(?m)^\s*[0-9]+ ((?:[0-9a-f]{2}:){15}[0-9a-f]{2})$", listing)
    keys = repo / "keys"
    keys.mkdir()
    (keys / f"{fingerprint}.plist").write_bytes(subprocess.check_output(
        ["bsdtar", "-xOqf", snapshot / "x86_64-repodata", "index-meta.plist"],
    ))


def check_rejected(result, payload, expected):
    assert result.returncode != 0 and expected in result.stderr, result.stdout + result.stderr
    assert not any((payload / "seed").iterdir()), "Staging populated the seed before rejecting the pair"
    assert not (payload / "roots").exists() and not list(payload.glob("account-names-*")), payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="verified installer input cache")
    parser.add_argument("legacy_repository", type=Path, help="local fixture supplying the Juniper 2.12 GRUB base")
    parser.add_argument("candidate_repository", type=Path,
                        help="local fixture supplying the current identity and matched GRUB 2.16 pair")
    parser.add_argument("iso", type=Path, help="pinned Void live ISO")
    parser.add_argument("--test-key", type=Path, help="reuse an existing disposable staging key")
    args = parser.parse_args()
    older = args.legacy_repository / "r1"
    newer = args.candidate_repository / "r1"
    tools = args.candidate_repository / "tools/usr/bin"
    common = [file for file in sorted(newer.glob("*.xbps"))
              if not re.match(r"grub-(?:[0-9]|x86_64-efi-)", file.name)]
    locked_efi = args.cache / "packages" / legacy_efi
    missing_efi = "The signed Juniper snapshot is missing grub-x86_64-efi for grub-2.16_1."
    cases = (
        ("matching", (newer / new_base, newer / new_efi), None),
        ("missing-efi", (newer / new_base,), missing_efi),
        ("mismatched", (newer / new_base, locked_efi),
         "The signed Juniper snapshot has mismatched GRUB utilities and EFI modules."),
        ("legacy", (older / legacy_base,), None),
        ("missing-base", (newer / new_efi,), "The signed Juniper snapshot is missing the GRUB base package (grub)."),
    )

    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="juniper-grub-staging-") as directory:
        work = Path(directory)
        if args.test_key is None:
            key = work / "staging-test-key.pem"
            subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True)
        else:
            key = args.test_key.resolve()
            if not key.is_file():
                parser.error("--test-key must be an existing regular file")
        for name, boot_archives, rejection in cases:
            fixture = work / name / "repo"
            payload = work / name / "payload"
            signed_snapshot(fixture, [*common, *boot_archives], tools, key)
            result = subprocess.run(
                [project / "scripts/stage-install-payload", args.cache, fixture, args.iso, payload, "cli"],
                capture_output=True, text=True,
            )
            if rejection:
                check_rejected(result, payload, rejection)
                print(f"{name} rejected before seeding or account inventory. {rejection}")
            else:
                assert result.returncode == 0, result.stdout + result.stderr
                assert (payload / "account-names-cli").is_file(), payload
                staged_efi = list((payload / "seed").glob("grub-x86_64-efi-*.xbps"))
                if name == "legacy":
                    assert staged_efi == [payload / "seed" / legacy_efi], staged_efi
                    assert filecmp.cmp(staged_efi[0], locked_efi, shallow=False)
                    print("legacy 2.12 snapshot staged the locked 2.12 EFI companion.")
                else:
                    assert not staged_efi, staged_efi
                    assert (payload / "juniper" / new_base).is_file()
                    assert (payload / "juniper" / new_efi).is_file()
                    print("matching 2.16 snapshot staged the signed pair.")

        output = work / "installer"
        result = subprocess.run(
            [project / "scripts/build-installer", args.cache, work / "missing-efi/repo", args.iso, output],
            capture_output=True, text=True,
        )
        check_rejected(result, output / "input", missing_efi)
        assert not (output / "juniper-install.iso").exists(), output
        print("build-installer rejected the missing companion before ISO creation.")


if __name__ == "__main__":
    main()
