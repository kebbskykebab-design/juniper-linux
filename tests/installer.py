#!/usr/bin/env python3
"""Exercise the Juniper optical or USB menu and console installers under QEMU/OVMF."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess

import pexpect


project = Path(__file__).resolve().parents[1]
version = (project / "rootfs/usr/share/juniper/version").read_text().strip()
title = f"Juniper Linux {version}"
logo_path = project / "rootfs/usr/share/juniper/logo.txt"
logo = logo_path.read_text()
profiles = {"cli": ("1", 4, "cedar-cli", "cedar", "1"), "xfce": ("2", 8, "juniper", "juniper", "2")}
serial_entries = {"menu": 1, "console": 3}
frontend_labels = {"menu": "Menu installer", "console": "Console fallback"}
live_prompt = "juniper-live# "
cancelled = "Installation cancelled. No disks were changed."


@contextmanager
def guest(out, name, args, drives, network):
    variables = out / f"{name}-vars.fd"
    shutil.copyfile(args.vars, variables)
    command = [
        "-machine", "q35,accel=kvm:tcg", "-m", "2048", "-smp", "2",
        "-display", "none", "-serial", "stdio", "-monitor", "none", "-no-reboot",
        "-nic", "user,restrict=on,model=virtio-net-pci" if network else "none",
        "-drive", f"if=pflash,readonly=on,format=raw,file={args.code}",
        "-drive", f"if=pflash,format=raw,file={variables}", *drives,
    ]
    with (out / f"{name}.log").open("x", buffering=1) as log, pexpect.spawn(
        "qemu-system-x86_64", command, encoding="utf-8", codec_errors="replace", timeout=240,
    ) as vm:
        vm.logfile_read = log
        yield vm
        vm.expect(pexpect.EOF, timeout=120)
        vm.close()
        if vm.exitstatus != 0:
            raise RuntimeError(f"QEMU failed. See {log.name}.")


def answer(vm, prompt, value):
    vm.expect_exact(prompt)
    vm.sendline(value)


def usb_drives(image, *, image_format="raw", readonly=True):
    access = "on" if readonly else "off"
    return [
        "-device", "qemu-xhci,id=xhci",
        "-drive", f"file={image},if=none,id=installer,format={image_format},readonly={access}",
        "-device", "usb-storage,bus=xhci.0,drive=installer,removable=on,bootindex=1",
    ]


def select_serial_entry(vm, interface):
    vm.expect_exact(f"{title} installer (serial console)")
    vm.send("\x1b[B" * serial_entries[interface] + "\r")


def enter_live_shell(vm):
    vm.expect_exact("Run juniper-install to open the Juniper installer menu.")


def open_menu(vm, *, change_identity=False):
    if not change_identity:
        answer(vm, live_prompt, "juniper-install")
        return
    vm.expect_exact(live_prompt)
    check(vm, r"""cat >/run/test-device-change.bash <<'EOF'
dialog() {
    command dialog "$@" || return
    if [[ $* == *' --title Confirm disk erase '* ]]; then
        touch /run/test-device-changed
    fi
}
blockdev() {
    if [[ -e /run/test-device-changed && $1 == --getdiskseq && ${!#} == /dev/vda ]]; then
        printf '99999999\n'
        command blockdev --getsize64 /dev/vda
    else
        command blockdev "$@"
    fi
}
EOF
test -s /run/test-device-change.bash""")
    answer(vm, live_prompt, "BASH_ENV=/run/test-device-change.bash juniper-install")


def menu_ready(vm):
    vm.expect_exact("Review and install")
    vm.expect_exact("Quit")


def menu_option(vm, choice):
    menu_ready(vm)
    vm.send(choice + "\r")


def check_disk_menu(vm, target, excluded):
    vm.expect_exact("No changes will be made here.")
    vm.expect_exact("Back")
    assert target in vm.before, "The disposable target disk is missing"
    for disk in excluded:
        assert disk not in vm.before, f"{disk} is listed as an eligible installation target"


def menu_user(vm, user, password, *, reject=None):
    menu_option(vm, "3")
    prompt = "Choose a username for your administrator account."
    if reject:
        answer(vm, prompt, "\x15" + reject)
        vm.expect_exact("Invalid username")
        vm.send("\r")
    answer(vm, prompt, "\x15" + user)
    answer(vm, "Enter the User password.", password)
    answer(vm, "Repeat the User password.", password)


def install_menu(vm, profile, root_password, user_password, *, cancel, change_identity=False,
                 excluded=("/dev/sr0",)):
    _, _, hostname, user, _ = profiles[profile]
    enter_live_shell(vm)
    open_menu(vm, change_identity=change_identity)
    if profile == "xfce":
        menu_user(vm, "lightdm", user_password)
    menu_option(vm, "1")
    vm.expect_exact("Xfce desktop (8 GiB minimum)")
    vm.send(("x" if profile == "xfce" else "") + "\r")
    menu_option(vm, "2")
    vm.expect_exact("Enter the hostname for the installed system.")
    vm.send(("\x15" + hostname if hostname != "juniper" else "") + "\r")
    if profile == "cli":
        menu_user(vm, user, user_password, reject="wheel" if cancel else None)
    menu_option(vm, "4")
    if cancel:
        answer(vm, "Enter the Root password.", "")
        answer(vm, "Repeat the Root password.", "")
        vm.expect_exact("Invalid passwords")
        vm.send("\r")
    answer(vm, "Enter the Root password.", root_password)
    answer(vm, "Repeat the Root password.", root_password)
    menu_option(vm, "5")
    vm.expect_exact("Disabled")
    vm.send(("\x1bOB" if profile == "xfce" else "") + "\r")
    menu_option(vm, "6")
    check_disk_menu(vm, "/dev/vda", excluded)
    vm.send("\r")
    if profile == "xfce":
        menu_option(vm, "7")
        vm.expect_exact("Choose a username available for the selected profile.")
        vm.send("\r")
        menu_user(vm, user, user_password, reject="lightdm")
    menu_option(vm, "7")
    vm.expect_exact("All existing partitions and files on the target disk will be erased.")
    profile_name = "CLI" if profile == "cli" else "Xfce desktop"
    network_name = "Wired DHCP" if profile == "cli" else "Disabled"
    settings = (
        f"Profile: {profile_name}", f"Hostname: {hostname}", f"User account: {user}",
        f"Networking: {network_name}", "Target disk: /dev/vda",
    )
    for setting in settings:
        assert setting in vm.before, f"The review does not display {setting}"
    if cancel:
        vm.send("\r")
        menu_option(vm, "7")
        vm.expect_exact("All existing partitions and files on the target disk will be erased.")
    vm.send("\t\r")
    answer(vm, "Type ERASE /dev/vda to continue.", "yes" if cancel else "ERASE /dev/vda")


def install_console(vm, profile, root_password, user_password, *, cancel, excluded=("/dev/vdb", "/dev/sr0")):
    choice, _, hostname, user, network_choice = profiles[profile]
    vm.expect(rf"{re.escape(title)} installer\r+\n")
    assert logo in vm.before.replace("\r", "")
    answer(vm, "Profile [1=CLI, 2=XFCE, q=cancel]: ", choice)
    if cancel:
        answer(vm, "Hostname [juniper]: ", "-invalid")
        vm.expect_exact("Use a single hostname label")
    answer(vm, "Hostname [juniper]: ", "" if hostname == "juniper" else hostname)
    if cancel or profile == "xfce":
        answer(vm, "Username [juniper]: ", "lightdm" if profile == "xfce" else "root")
        vm.expect_exact("Choose an unused username")
    answer(vm, "Username [juniper]: ", "" if user == "juniper" else user)
    if cancel:
        answer(vm, "User password: ", "x" * 512)
        answer(vm, "Repeat User password: ", "x" * 512)
        vm.expect_exact("Enter matching passwords of 1 to 511 bytes")
    answer(vm, "User password: ", user_password)
    answer(vm, "Repeat User password: ", user_password)
    answer(vm, "Root password: ", root_password)
    answer(vm, "Repeat Root password: ", root_password)
    answer(vm, "Networking [1=wired DHCP, 2=disabled] (1): ", network_choice)
    if cancel:
        for disk in excluded:
            answer(vm, "Target disk by path (or q to cancel): ", disk)
            assert disk not in vm.before, f"{disk} is listed as an eligible installation target"
            vm.expect_exact("Choose a whole disk from the displayed list.")
    answer(vm, "Target disk by path (or q to cancel): ", "/dev/vda")
    answer(vm, "Type ERASE /dev/vda to continue: ", "yes" if cancel else "ERASE /dev/vda")


def install_media(args, out, interface, profile, target, root_password, user_password, *,
                  cancel=False, change_identity=False):
    if args.usb:
        drives = usb_drives(args.usb)
        excluded = ("/dev/sda",)
    else:
        drives = ["-boot", "order=d", "-drive", f"file={args.iso},media=cdrom,format=raw,readonly=on"]
        excluded = ("/dev/sr0",)
    drives.extend(["-drive", f"file={target},if=virtio,format=raw"])
    phase = "change-identity" if change_identity else "cancel-install" if cancel else "installer"
    if cancel:
        excluded = ("/dev/vdb", *excluded)
        bystander = out / "read-only.raw"
        with bystander.open("xb") as file:
            file.write(b"unchanged bystander")
            file.truncate(8 * 1024**3)
        drives.extend(["-drive", f"file={bystander},if=virtio,readonly=on,format=raw"])

    with guest(out, phase, args, drives, network=False) as vm:
        select_serial_entry(vm, interface)
        if interface == "console":
            install_console(vm, profile, root_password, user_password, cancel=cancel, excluded=excluded)
        else:
            install_menu(vm, profile, root_password, user_password, cancel=cancel,
                         change_identity=change_identity, excluded=excluded)
        if change_identity:
            result = "The selected disk has changed or is in use. Restart the installer."
        else:
            result = cancelled if cancel else f"{title} installation complete"
        failure = live_prompt if interface == "menu" else "Installation ended. Review the messages above before retrying."
        if vm.expect_exact([result, failure], timeout=1200):
            raise RuntimeError(f"Installation failed. See {vm.logfile_read.name}.")
        if interface == "menu":
            answer(vm, live_prompt, "exit")
        answer(vm, "Press Enter to power off.", "")

    transcript = (out / f"{phase}.log").read_text()
    assert "Welcome to Void" not in transcript and "Void Linux" not in transcript
    assert root_password not in transcript and user_password not in transcript
    if cancel or change_identity:
        assert target.stat().st_blocks == 0, "A refused installation wrote to the fresh disk"
    if cancel:
        with bystander.open("rb") as file:
            assert file.read(20) == b"unchanged bystander\x00"


def check(vm, command, timeout=120):
    vm.sendline(f"({command}); printf '\\nCHECK=%d\\n' \"$?\"")
    vm.expect(r"\nCHECK=(\d+)\r*\n", timeout=timeout)
    if vm.match.group(1) != "0":
        raise RuntimeError(f"Guest check failed: {command}\n{vm.before[-1200:]}")


def boot_installed(args, out, profile, target, root_password, user_password):
    _, _, hostname, user, _ = profiles[profile]
    with guest(out, "boot", args, ["-drive", f"file={target},if=virtio,format=raw"], network=True) as vm:
        vm.expect_exact("Juniper GNU/Linux")
        vm.expect_exact("Welcome to Juniper Linux!")
        answer(vm, f"{hostname} login: ", user)
        answer(vm, "Password: ", user_password)
        if vm.expect_exact([f"[{user}@{hostname} ~]$ ", "Login incorrect"]):
            raise RuntimeError(f"The installed user could not log in. See {out / 'boot.log'}.")
        if profile == "cli":
            motd = vm.before.replace("\r", "")
            small_logo = subprocess.check_output([
                "awk", "-f", project / "packages/base/juniper-branding/files/small-logo.awk", logo_path,
            ], text=True)
            assert motd.splitlines().count(title) == 1, motd
            assert f"{small_logo}\n{title}\nHostname: {hostname}\n" in motd, motd
            assert "\nArchitecture: x86_64\n" in motd, motd
            assert re.search(r"^Uptime: \d+d \d{2}h \d{2}m$", motd, re.M), motd
            kernel = re.search(r"^Kernel: (\S+)$", motd, re.M)
            assert kernel, motd
            check(vm, f'test "$(uname -r)" = {shlex.quote(kernel.group(1))}')
        check(vm, f'test "$(id -un):$HOME" = "{user}:/home/{user}" && id -Gn | tr " " "\\n" | grep -Fxq wheel')
        vm.sendline("exit")
        answer(vm, f"{hostname} login: ", "root")
        answer(vm, "Password: ", root_password)
        if vm.expect_exact([f"[root@{hostname} ~]# ", "Login incorrect"]):
            raise RuntimeError(f"Root could not log in. See {out / 'boot.log'}.")
        vm.sendline("stty -echo")
        reserved = subprocess.check_output([
            "bsdtar", "-xOqf", args.iso, f"juniper/account-names-{profile}",
        ], text=True).strip()
        check(vm, f'test "$(cut -d: -f1 /etc/passwd /etc/group | LC_ALL=C sort -u | grep -Fxv {user})"'
                  f' = {shlex.quote(reserved)}')
        check(vm, f"""test "$(id -u)" = 0 && test "$(hostname)" = {hostname} &&
                     grep -Fxq {hostname} /etc/hostname &&
                     grep -Fxq '127.0.1.1 {hostname}' /etc/hosts &&
                     . /etc/os-release && test "$ID/$VERSION_ID" = juniper/{version} &&
                     test -d /sys/firmware/efi && test "$(cat /proc/1/comm)" = runit &&
                     test "$(findmnt -no FSTYPE /)" = ext4 &&
                     test "$(findmnt -no FSTYPE /boot/efi)" = vfat &&
                     test -s /boot/efi/EFI/BOOT/BOOTX64.EFI &&
                     grep -Fq "root=UUID=$(findmnt -no UUID /)" /boot/grub/grub.cfg &&
                     grep -Fxq 'nohook hostname' /etc/dhcpcd.conf &&
                     ! xbps-query -L 2>/dev/null | grep -E 'repo-default\\.voidlinux|10\\.0\\.2\\.2:18080'""")
        if profile == "cli":
            check(vm, "! xbps-query -p pkgver juniper-desktop-xfce && test -L /var/service/dhcpcd")
            # Restricted QEMU networking assigns a DHCP lease on its local subnet.
            check(vm, """for i in $(seq 1 30); do
                         ip -4 -o addr show scope global dynamic | grep -q ' inet ' && exit 0
                         sleep 1
                         done
                         exit 1""")
        else:
            check(vm, "xbps-query -p pkgver juniper-desktop-xfce && sv status dbus lightdm | grep -c '^run:' | grep -qx 2")
            check(vm, 'test ! -L /var/service/dhcpcd && test -z "$(ip -4 -o addr show scope global)"')
        vm.sendline("poweroff")
    assert "Welcome to Void" not in (out / "boot.log").read_text()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("iso", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--usb", type=Path, help="boot the USB image built from the supplied ISO")
    parser.add_argument("--profile", choices=profiles)
    parser.add_argument("--interface", choices=serial_entries, help="test only the selected installer interface")
    parser.add_argument("--code", type=Path, default="/usr/share/OVMF/OVMF_CODE.fd")
    parser.add_argument("--vars", type=Path, default="/usr/share/OVMF/OVMF_VARS.fd")
    args = parser.parse_args()
    args.iso = args.iso.resolve(strict=True)
    if not args.iso.is_file():
        parser.error("iso must be a regular file")
    if args.usb:
        args.usb = args.usb.resolve(strict=True)
        if not args.usb.is_file():
            parser.error("usb must be a regular file")
    os.umask(0o077)
    args.output.mkdir(mode=0o700)

    if args.interface:
        combinations = [(args.interface, profile) for profile in ([args.profile] if args.profile else profiles)]
    else:
        combinations = [(interface, profile) for interface in ("console", "menu") for profile in profiles]
        if args.profile:
            combinations = [(interface, profile) for interface, profile in combinations if profile == args.profile]

    for interface, profile in combinations:
        out = args.output.resolve() / interface / profile
        out.mkdir(mode=0o700, parents=True)
        target = out / "juniper.raw"
        with target.open("xb") as disk:
            disk.truncate(profiles[profile][1] * 1024**3)
        root_password = secrets.token_hex(16)
        user_password = secrets.token_hex(12) + (":QA!" if profile == "cli" else "")
        (out / "console-password").write_text(root_password + "\n")
        if profile == "xfce":
            (out / "desktop-password").write_text(user_password + "\n")
        if profile == "cli":
            install_media(args, out, interface, profile, target, root_password, user_password, cancel=True)
            if interface == "console":
                print("Console fallback: passed read-only disk rejection, media rejection and erase-confirmation refusal.", flush=True)
            else:
                print("Menu installer: passed read-only disk exclusion and erase-confirmation refusal.", flush=True)
                install_media(args, out, interface, profile, target, root_password, user_password, change_identity=True)
                print("Menu installer: refused a changed target identity without writing to disk.", flush=True)
        install_media(args, out, interface, profile, target, root_password, user_password)
        boot_installed(args, out, profile, target, root_password, user_password)
        label = "CLI with DHCP and a custom hostname" if profile == "cli" else "Xfce with networking disabled"
        print(f"{frontend_labels[interface]}: installed and booted {label}.", flush=True)


if __name__ == "__main__":
    main()
