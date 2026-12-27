#!/usr/bin/env python3
# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start a networkless VM with exactly one writable, newly allocated target disk."""
import sys
import pexpect

iso = sys.argv[1]
args = ["-machine", "q35,accel=kvm:tcg", "-m", "2048", "-smp", "2",
        "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", "none",
        "-no-reboot", "-kernel", "boot/vmlinuz", "-initrd", "boot/initrd",
        "-append", "root=live:CDLABEL=VOID_LIVE rd.live.overlay.overlayfs=1 ro "
                   "console=ttyS0,115200 rd.luks=0 rd.md=0 panic=1 init=/bin/bash",
        "-drive", f"file={iso},media=cdrom,readonly=on,format=raw",
        "-drive", "file=building.raw,format=raw,if=none,id=target",
        "-device", "virtio-blk-pci,drive=target,serial=JUNIPER-NEW-DISK",
        "-drive", "file=payload.iso,format=raw,if=virtio,readonly=on"]
with open("installer.log", "xb") as log, pexpect.spawn("qemu-system-x86_64", args,
                                                       timeout=600) as vm:
    vm.logfile_read = log
    vm.expect(rb"(?:bash[^\r\n]*|root[^\r\n]*)# ")
    vm.sendline(b"mkdir /input && mount -o ro /dev/vdb /input && bash /input/provision-guest --batch; "
                b"echo JUNIPER-INSTALL-STATUS=$?")
    while True:
        match = vm.expect([rb"JUNIPER-INSTALL-STATUS=(\d+)",
                           rb"\[Juniper installer\] ([^\r\n]+)\r+\n",
                           rb"(Juniper installer failed during [^\r\n]+)\r+\n"], timeout=1800)
        if match == 0:
            break
        print(vm.match.group(1).decode(errors="replace"), flush=True)
    if vm.match.group(1) != b"0":
        sys.exit("Installer failed. See installer.log.")
    vm.sendline(b"sync; echo o > /proc/sysrq-trigger")
    vm.expect(pexpect.EOF, timeout=60)
