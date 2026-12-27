#!/usr/bin/env python3
"""Check UEFI USB boot and disk refusals with disposable QEMU overlays."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess

from installer import (
    answer, cancelled, check, check_disk_menu, enter_live_shell, guest,
    install_console, live_prompt, menu_option, menu_ready, open_menu, select_serial_entry, usb_drives,
)


disk_size = 4 * 1024**3


def blank_disk(path):
    with path.open("xb") as file:
        file.truncate(disk_size)
    return path


def overlay(base, output):
    subprocess.run([
        "qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", base, output,
        str(max(base.stat().st_size, disk_size)),
    ], check=True)
    return output


def check_no_writes(image):
    extents = json.loads(subprocess.check_output(["qemu-img", "map", "--output=json", image]))
    assert not any(extent["depth"] == 0 and extent["present"] for extent in extents), image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--code", type=Path, default="/usr/share/OVMF/OVMF_CODE.fd")
    parser.add_argument("--vars", type=Path, default="/usr/share/OVMF/OVMF_VARS.fd")
    args = parser.parse_args()
    image = args.image.resolve(strict=True)
    if not image.is_file():
        parser.error("image must be a regular file")
    os.umask(0o077)
    out = args.output.resolve()
    out.mkdir(mode=0o700)
    target = blank_disk(out / "juniper.raw")
    mounted = blank_disk(out / "mounted.raw")
    swap = blank_disk(out / "swap.raw")
    subprocess.run(["sfdisk", "--quiet", "--no-reread", "--no-tell-kernel", mounted],
                   input="label: gpt\nstart=2048, size=64MiB, type=L\n", text=True, check=True)
    subprocess.run(["mkfs.ext4", "-q", "-b", "4096", "-E", "offset=1048576", mounted, "16384"], check=True)
    subprocess.run(["mkswap", swap], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    usb = overlay(image, out / "usb.qcow2")
    mounted_overlay = overlay(mounted, out / "mounted.qcow2")
    swap_overlay = overlay(swap, out / "swap.qcow2")

    drives = [
        *usb_drives(usb, image_format="qcow2", readonly=False),
        "-drive", f"file={target},if=virtio,format=raw",
        "-drive", f"file={mounted_overlay},if=virtio,format=qcow2",
        "-drive", f"file={swap_overlay},if=virtio,format=qcow2",
    ]
    excluded = ("/dev/sda", "/dev/vdb", "/dev/vdc")
    with guest(out, "usb", args, drives, network=False) as vm:
        select_serial_entry(vm, "menu")
        enter_live_shell(vm)
        vm.expect_exact(live_prompt)
        check(vm, f"""test "$(lsblk -dnro TRAN /dev/sda)" = usb &&
                     test "$(blockdev --getro /dev/sda)" = 0 &&
                     test "$(blockdev --getsize64 /dev/sda)" -ge {disk_size} &&
                     case "$(findmnt -rn -o SOURCE -M /run/initramfs/live)" in
                         /dev/sda|/dev/sda[0-9]*) exit 0 ;;
                         *) exit 1 ;;
                     esac""")
        check(vm, """mkdir -p /mnt/juniper-test && mount -o ro,noload /dev/vdb1 /mnt/juniper-test &&
                     swapon /dev/vdc && findmnt -rn -o SOURCE -M /mnt/juniper-test | grep -Fxq /dev/vdb1 &&
                     grep -q '^/dev/vdc[[:space:]]' /proc/swaps""")
        open_menu(vm)
        menu_option(vm, "6")
        check_disk_menu(vm, "/dev/vda", excluded)
        vm.send("\x1b")
        menu_ready(vm)
        vm.send("\x1b")
        vm.expect_exact(cancelled)
        answer(vm, live_prompt, "bash /run/initramfs/live/juniper/provision-guest --interactive /run/initramfs/live/juniper")
        install_console(vm, "cli", secrets.token_hex(16), secrets.token_hex(12), cancel=True, excluded=excluded)
        vm.expect_exact(cancelled)
        answer(vm, live_prompt, "exit")
        answer(vm, "Press Enter to power off.", "")

    assert target.stat().st_blocks == 0, "Cancellation wrote to the fresh installation disk"
    for disk in (usb, mounted_overlay, swap_overlay):
        check_no_writes(disk)
    print("USB storage: both installers excluded writable media, a mounted disk and active swap, and cancelled without writes.",
          flush=True)


if __name__ == "__main__":
    main()
