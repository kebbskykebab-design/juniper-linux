#!/usr/bin/env python3
"""Check that cancelling the real installer preserves a used disposable GPT disk."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess

import installer


MIB = 1024**2
PARTITION_START = 2048
PARTITION_SECTORS = 65536
SECTOR_SIZE = 512


def checked_media(parser, value):
    if value is None:
        return None
    path = value.resolve(strict=True)
    if not path.is_file() or "," in str(path):
        parser.error(f"expected a regular media file with no commas in its path: {value}")
    return path


def fixture(out):
    files = out / "original-files"
    files.mkdir()
    (files / "keep-me.txt").write_text("Juniper QA: data from an existing installation\n")
    partition = out / "filesystem.raw"
    with partition.open("xb") as stream:
        stream.truncate(PARTITION_SECTORS * SECTOR_SIZE)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(files), str(partition)], check=True)
    disk = out / "existing.raw"
    with disk.open("xb") as stream:
        stream.truncate(installer.profiles["cli"][1] * 1024**3)
    with (out / "partition-layout.log").open("x") as log:
        subprocess.run(
            ["sfdisk", "--no-reread", "--no-tell-kernel", str(disk)],
            input=f"label: gpt\nstart={PARTITION_START}, size={PARTITION_SECTORS}, type=linux, name=existing-data\n",
            text=True, check=True, stdout=log, stderr=subprocess.STDOUT,
        )
    with disk.open("r+b") as dest, partition.open("rb") as source:
        dest.seek(PARTITION_START * SECTOR_SIZE)
        shutil.copyfileobj(source, dest)
    return disk


def disk_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args, interface):
    out = args.output / interface
    out.mkdir()
    disk = fixture(out)
    before = disk_hash(disk)
    original_size = disk.stat().st_size
    if args.usb:
        drives = installer.usb_drives(args.usb)
        excluded = ("/dev/sda",)
    else:
        drives = ["-boot", "order=d", "-drive", f"file={args.iso},media=cdrom,format=raw,readonly=on"]
        excluded = ("/dev/sr0",)
    drives.extend(["-drive", f"file={disk},if=virtio,format=raw"])
    with installer.guest(out, "cancel-existing", args, drives, network=False) as vm:
        installer.select_serial_entry(vm, interface)
        interact = installer.install_console if interface == "console" else installer.install_menu
        interact(vm, "cli", secrets.token_hex(16), secrets.token_hex(16), cancel=True, excluded=excluded)
        vm.expect_exact(installer.cancelled)
        if interface == "menu":
            installer.answer(vm, installer.live_prompt, "exit")
        installer.answer(vm, "Press Enter to power off.", "")
    after = disk_hash(disk)
    passed = original_size == disk.stat().st_size and before == after
    evidence = {"interface": interface, "media": "usb" if args.usb else "optical",
                "bytes": original_size, "before_sha256": before, "after_sha256": after, "passed": passed}
    (out / "disk-evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
    if not passed:
        raise RuntimeError(f"{interface}: cancel modified the existing GPT disk image; see {out}")
    print(f"{interface}: cancelled and preserved all {original_size} bytes (SHA-256 {after})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path)
    parser.add_argument("output", type=Path, help="new evidence directory under .juniper-build")
    parser.add_argument("--usb", type=Path)
    parser.add_argument("--code", type=Path, default="/usr/share/OVMF/OVMF_CODE.fd")
    parser.add_argument("--vars", type=Path, default="/usr/share/OVMF/OVMF_VARS.fd")
    args = parser.parse_args()
    for key in ("iso", "usb", "code", "vars"):
        setattr(args, key, checked_media(parser, getattr(args, key)))
    args.output = args.output.absolute()
    if "," in str(args.output) or ".juniper-build" not in args.output.resolve().parts[:-1]:
        parser.error("output must be inside .juniper-build, without commas in its path")
    os.umask(0o077)
    args.output.mkdir()
    for interface in ("menu", "console"):
        run(args, interface)


if __name__ == "__main__":
    main()
