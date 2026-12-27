#!/usr/bin/env python3
"""Exercise the installed GRUB pair and standalone disk recovery on UEFI QEMU."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import plistlib
import re
import runpy
import shutil
import subprocess


upgrade = runpy.run_path(str(Path(__file__).with_name("offline-upgrade.py")))
guest, check, login = (upgrade[name] for name in ("guest", "check", "login"))
installed_packages = upgrade["installed_packages"]
boot_config = upgrade["boot_config"]
no_medium = upgrade["no_medium"]
esp_loader = "/boot/efi/EFI/BOOT/BOOTX64.EFI"
efi_modules = "/usr/lib/grub/x86_64-efi"
boot_modules = "/boot/grub/x86_64-efi"
local_timeout = "grep -Eq '^[[:space:]]*set timeout=2$' /boot/grub/grub.cfg"
versions = {"old": ("2.12_3", "2.12_2", "2.12"), "new": ("2.16_1", "2.16_1", "2.16")}


def module_inventory(vm, prompt, path):
    return check(vm, prompt, f"cd {path} && LC_ALL=C sha256sum -- *.mod")


def check_pair(vm, prompt, args, state):
    base, efi, upstream = versions[state]
    check(vm, prompt, f"""
        {boot_config} &&
        test "$(grub-probe --target=fs /)" = ext2 &&
        test "$(grub-probe --target=fs /boot/efi)" = fat &&
        test "$(xbps-query -p pkgver grub)" = grub-{base} &&
        test "$(xbps-query -p pkgver grub-x86_64-efi)" = grub-x86_64-efi-{efi} &&
        grub-install --version | grep -Eq '(^| ){upstream.replace(".", "[.]")}$' &&
        grub-script-check /boot/grub/grub.cfg &&
        cmp {efi_modules}/normal.mod {boot_modules}/normal.mod
    """)
    if state == "new":
        if module_inventory(vm, prompt, efi_modules) != module_inventory(vm, prompt, boot_modules):
            raise RuntimeError("The boot directory modules differ from the installed EFI package.")
    result = check(vm, prompt, f"""
        xbps-query -p pkgver grub &&
        xbps-query -p pkgver grub-x86_64-efi &&
        grub-install --version &&
        uname -r &&
        sha256sum {esp_loader} {efi_modules}/normal.mod {boot_modules}/normal.mod
    """)
    upgrade["check_profile"](vm, prompt, args.profile == "xfce")
    return result


def before_backup(args, disk, variables, hostname, credential):
    with guest(args, "before-upgrade", disk, variables) as (vm, _):
        prompt, _ = login(vm, hostname, "0.3", credential)
        evidence = check_pair(vm, prompt, args, "old")
        test_user = "juniper" if args.profile == "xfce" else "cedar"
        check(vm, prompt, fr"""
            printf '\nGRUB_TIMEOUT=2\n' >> /etc/default/grub &&
            printf '\n# Local site menu settings\n' >> /etc/grub.d/40_custom &&
            runuser -u {test_user} -- sh -c 'printf "%s\n" "User data before maintenance" > ~/boot-qa.txt' &&
            grub-mkconfig -o /boot/grub/grub.cfg &&
            sha256sum /etc/default/grub /etc/grub.d/40_custom /etc/hostname /etc/fstab \
                /home/{test_user}/boot-qa.txt > /root/grub-qa-data.sha256 &&
            sha256sum {esp_loader} /boot/grub/grub.cfg \
                {efi_modules}/normal.mod {boot_modules}/normal.mod > /root/grub-qa-old-boot.sha256 &&
            {installed_packages} > /root/grub-qa-packages &&
            uname -r > /root/grub-qa-kernel
        """)
    (args.output / "before.txt").write_text(evidence + "\n")


def apply_pair(args, disk, variables, hostname, credential):
    with guest(args, "upgrade", disk, variables, medium=True) as (vm, _):
        prompt, _ = login(vm, hostname, "0.3", credential)
        check(vm, prompt, "sha256sum --strict -c /root/grub-qa-old-boot.sha256")
        upgrade["plan_and_upgrade"](vm, prompt, args, ["grub-2.16_1", "grub-x86_64-efi-2.16_1"])
        check(vm, prompt, f"""
            ! sha256sum -c /root/grub-qa-old-boot.sha256 --status &&
            ! sha256sum -c --status <(grep -F '  {esp_loader}' /root/grub-qa-old-boot.sha256) &&
            {local_timeout} &&
            sha256sum --strict -c /root/grub-qa-data.sha256 &&
            sha256sum {esp_loader} /boot/grub/grub.cfg \
                {efi_modules}/normal.mod {boot_modules}/normal.mod > /root/grub-qa-new-boot.sha256
        """)
        for module in ("erofs", "f2fs", "nilfs2"):
            check(vm, prompt, f"test ! -e {efi_modules}/{module}.mod && test ! -e {boot_modules}/{module}.mod")


def check_upgraded(vm, prompt, args):
    evidence = check_pair(vm, prompt, args, "new")
    check(vm, prompt, f"""
        {no_medium} &&
        sha256sum --strict -c /root/grub-qa-data.sha256 /root/grub-qa-new-boot.sha256 &&
        uname -r | cmp /root/grub-qa-kernel - &&
        ( {installed_packages} ) | sed '/^grub-/d' > /run/unaffected-packages &&
        sed '/^grub-/d' /root/grub-qa-packages | cmp /run/unaffected-packages - &&
        {local_timeout}
    """)
    return evidence


def verify_boots(args, disk, backup, backup_variables, hostname, credential):
    cold_variables = args.output / "cold-vars.fd"
    shutil.copyfile(args.vars, cold_variables)
    with guest(args, "cold-and-warm", disk, cold_variables, reboot=True) as (vm, _):
        prompt, _ = login(vm, hostname, "0.3", credential)
        (args.output / "cold.txt").write_text(check_upgraded(vm, prompt, args) + "\n")
        vm.sendline("reboot")
        prompt, _ = login(vm, hostname, "0.3", credential)
        (args.output / "warm.txt").write_text(check_upgraded(vm, prompt, args) + "\n")

    restored = args.output / "restored.qcow2"
    restored_variables = args.output / "restored-vars.fd"
    upgrade["overlay"](backup, restored, "qcow2")
    shutil.copyfile(backup_variables, restored_variables)
    with guest(args, "restored", restored, restored_variables) as (vm, _):
        prompt, _ = login(vm, hostname, "0.3", credential)
        result = check_pair(vm, prompt, args, "old")
        check(vm, prompt, f"""
            {no_medium} &&
            sha256sum --strict -c /root/grub-qa-data.sha256 /root/grub-qa-old-boot.sha256 &&
            {installed_packages} | cmp /root/grub-qa-packages -
        """)
        (args.output / "restored.txt").write_text(result + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("cli", "xfce"))
    parser.add_argument("image", type=Path, help="directory with the regular Juniper 0.3 QA disk")
    parser.add_argument("medium", type=Path, help="signed, read-only JUNIPER_UPGRADE ISO")
    parser.add_argument("public_key", type=Path, help="independently trusted QA public PEM")
    parser.add_argument("trusted_plist", type=Path, help="public key plist already installed on the QA disk")
    parser.add_argument("output", type=Path, help="new directory for disposable overlays and boot evidence")
    parser.add_argument("--code", type=Path, default=Path("/usr/share/OVMF/OVMF_CODE.fd"))
    parser.add_argument("--vars", type=Path, default=Path("/usr/share/OVMF/OVMF_VARS.fd"))
    args = parser.parse_args()
    for name in ("image", "medium", "public_key", "trusted_plist", "code", "vars"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    baseline = (args.image / "juniper.raw").resolve(strict=True)
    for path in (baseline, args.medium, args.code, args.vars, args.public_key, args.trusted_plist):
        if not path.is_file() or "," in str(path):
            parser.error(f"expected a regular file with no commas: {path}")
    if not re.fullmatch(r"(?:[a-f0-9]{2}:){15}[a-f0-9]{2}\.plist", args.trusted_plist.name):
        parser.error("expected a fingerprint-based XBPS trust plist filename")
    public = args.public_key.read_bytes()
    trust = args.trusted_plist.read_bytes()
    if not public.startswith(b"-----BEGIN PUBLIC KEY-----\n") or plistlib.loads(trust)["public-key"] != public:
        parser.error("the independently trusted public PEM must match the installed XBPS public key")
    args.trust_digest = hashlib.sha256(trust).hexdigest()
    args.public_base64 = base64.b64encode(public).decode("ascii")
    credential = (args.image / "console-password").read_text().strip()
    hostname = "cedar-cli" if args.profile == "cli" else "juniper"
    args.output = args.output.resolve()
    if "," in str(args.output):
        parser.error("the output directory path must have no commas")
    os.umask(0o077)
    args.output.mkdir(mode=0o700)
    disk = args.output / "upgrade.qcow2"
    variables = args.output / "upgrade-vars.fd"
    upgrade["overlay"](baseline, disk, "raw")
    shutil.copyfile(args.vars, variables)
    before_backup(args, disk, variables, hostname, credential)

    backup = args.output / "backup.qcow2"
    backup_variables = args.output / "backup-vars.fd"
    subprocess.run(["qemu-img", "convert", "-q", "-O", "qcow2", disk, backup], check=True)
    subprocess.run(["qemu-img", "check", "-q", backup], check=True)
    shutil.copyfile(variables, backup_variables)

    apply_pair(args, disk, variables, hostname, credential)
    verify_boots(args, disk, backup, backup_variables, hostname, credential)
    print(f"{args.profile}: authenticated matched GRUB upgrade, UEFI cold boot, warm reboot and backup recovery passed.")


if __name__ == "__main__":
    main()
