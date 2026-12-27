#!/usr/bin/env python3
"""Rehearse a signed 0.2-to-0.3 upgrade and backup recovery on QEMU overlays."""

import argparse
import base64
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import runpy
import secrets
from shlex import quote
import shutil
import subprocess
import time

import pexpect
from pexpect.fdpexpect import fdspawn


identity = runpy.run_path(str(Path(__file__).with_name("identity-upgrade.py")))
check, login = identity["check"], identity["login"]
mountpoint = "/mnt/juniper-upgrade"
repository = f"-i -R {mountpoint}/repo"
old_kernel = "6.12.119_1"
custom_hostname = "cedar-qa"
no_medium = f"test ! -e /dev/disk/by-label/JUNIPER_UPGRADE && ! findmnt -rn --mountpoint {mountpoint}"
boot_config = "test -d /sys/firmware/efi && test \"$(findmnt -no FSTYPE /)\" = ext4 && "
boot_config += "test \"$(findmnt -no FSTYPE /boot/efi)\" = vfat && test -s /boot/efi/EFI/BOOT/BOOTX64.EFI && "
boot_config += 'grep -Fq "root=UUID=$(findmnt -no UUID /)" /boot/grub/grub.cfg'


def monitor_response(reader):
    reader.expect_exact("\r\n", timeout=15)
    return json.loads(reader.before)


def monitor_command(writer, reader, command, **arguments):
    writer.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
    while True:
        response = monitor_response(reader)
        if "event" not in response:
            if "error" in response:
                raise RuntimeError(f"QEMU {command} failed: {response['error']}")
            return


@contextmanager
def guest(args, name, disk, variables, *, medium=False, desktop=False, reboot=False):
    out = args.output
    cmd = ["-machine", "q35,accel=kvm:tcg", "-m", "2048", "-smp", "2", "-vga", "std",
           "-drive", f"if=pflash,format=raw,readonly=on,file={args.code}",
           "-drive", f"if=pflash,format=raw,file={variables}",
           "-drive", f"if=virtio,format=qcow2,file={disk}",
           "-boot", "order=c", "-display", "none", "-nic", "none",
           "-monitor", "none", "-serial", "stdio"]
    if not reboot:
        cmd += ["-no-reboot"]
    if medium:
        cmd += ["-drive", f"file={args.medium},media=cdrom,format=raw,readonly=on"]
    with ExitStack() as stack:
        monitor = None
        if desktop:
            incoming, outgoing = out / f"{name}.in", out / f"{name}.out"
            os.mkfifo(incoming, 0o600)
            os.mkfifo(outgoing, 0o600)
            writer = stack.enter_context(os.fdopen(os.open(incoming, os.O_RDWR), "w", buffering=1))
            recv = stack.enter_context(os.fdopen(os.open(outgoing, os.O_RDWR), "rb", buffering=0))
            monitor = writer, fdspawn(recv, encoding="utf-8")
            cmd += ["-qmp", f"pipe:{name}"]
        log = stack.enter_context((out / f"{name}.log").open("x", buffering=1))
        vm = stack.enter_context(pexpect.spawn("qemu-system-x86_64", cmd, cwd=str(out),
                                 encoding="utf-8", codec_errors="replace", timeout=360))
        vm.logfile_read = log
        if monitor:
            assert "QMP" in monitor_response(monitor[1])
            monitor_command(*monitor, "qmp_capabilities")
        yield vm, monitor
        vm.sendline("poweroff")
        vm.expect(pexpect.EOF, timeout=180)
        vm.close()
        if vm.exitstatus != 0:
            raise RuntimeError(f"QEMU failed. See {log.name}.")


def files_verified(vm, prompt, args):
    trusted = quote(f"/var/db/xbps/keys/{args.trusted_plist.name}")
    check(vm, prompt, fr"""mkdir -p {mountpoint} &&
        mount -t iso9660 -o ro,nosuid,nodev,noexec /dev/disk/by-label/JUNIPER_UPGRADE {mountpoint} &&
        test "$(ls /sys/class/net)" = lo &&
        printf '%s  %s\n' {args.trust_digest} {trusted} | sha256sum --strict -c &&
        printf '%s' {quote(args.public_base64)} | base64 -d > /run/juniper-upgrade.pem""")
    check(vm, prompt, fr"""cd {mountpoint} &&
        cmp /run/juniper-upgrade.pem integration-public.pem &&
        openssl dgst -sha256 -verify /run/juniper-upgrade.pem -signature SHA256SUMS.sig SHA256SUMS &&
        test -z "$(find repo -mindepth 1 ! -type f -print -quit)" &&
        {{ find ./repo -mindepth 1 -type f; printf '%s\n' ./installed-inputs.json ./integration-public.pem; }} |
        LC_ALL=C sort > /run/juniper-upgrade-files &&
        cut -c 67- SHA256SUMS | LC_ALL=C sort | cmp /run/juniper-upgrade-files - &&
        sha256sum --quiet --strict -c SHA256SUMS""", timeout=600)
    check(vm, prompt, f"""cd {mountpoint}/repo &&
        for package in *.xbps; do
            openssl dgst -sha256 -verify /run/juniper-upgrade.pem \
                -signature "$package.sig2" "$package" >/dev/null || exit 1
        done""", timeout=600)


def plan_and_upgrade(vm, prompt, args, expected):
    files_verified(vm, prompt, args)
    plan = check(vm, prompt, f"xbps-install {repository} -un", timeout=180)
    (args.output / "transaction.txt").write_text(plan + "\n")
    rows = [line.split() for line in plan.splitlines() if line.strip()]
    if len(rows) != len(expected) or any(row[1:4:2] != ["update", f"{mountpoint}/repo"] for row in rows) or {
            row[0] for row in rows} != set(expected):
        raise RuntimeError(f"Unexpected XBPS plan in {args.output / 'transaction.txt'}")
    check(vm, prompt, f"xbps-install {repository} -uy", timeout=900)
    for package in expected:
        name = package.rsplit("-", 1)[0]
        check(vm, prompt, f'test "$(xbps-query -p pkgver {quote(name)})" = {quote(package)}')
    if any(package.startswith(("grub-x86_64-efi-", "grub-")) for package in expected):
        check(vm, prompt, "grub-install --target=x86_64-efi --efi-directory=/boot/efi "
                          "--bootloader-id=Juniper --removable --no-nvram && "
                          "grub-mkconfig -o /boot/grub/grub.cfg", timeout=300)
    check(vm, prompt, f"pending=$(xbps-install {repository} -un) && test -z \"$pending\" && umount {mountpoint}")


def check_login(vm, username, password):
    vm.sendline("exit")
    vm.expect_exact(f"{custom_hostname} login: ")
    vm.sendline(username)
    vm.expect_exact("Password: ")
    vm.sendline(password)
    user_prompt = f"[{username}@{custom_hostname} ~]$ "
    if vm.expect_exact([user_prompt, "Login incorrect"]):
        raise RuntimeError(f"Serial authentication failed for {username}.")
    vm.sendline("stty -echo")
    vm.expect_exact(user_prompt)
    check(vm, user_prompt, f'test "$(id -un):$HOME" = {username}:/home/{username} && '
                           "grep -Fxq 'Home data before upgrade' ~/Documents/local.txt && "
                           "fastfetch --pipe true | grep -Fxq JUNIPER_LOCAL_CONFIG")


def relogin_as_root(vm, prompt, password):
    vm.sendline("exit")
    vm.expect_exact(f"{custom_hostname} login: ")
    vm.sendline("root")
    vm.expect_exact("Password: ")
    vm.sendline(password)
    vm.expect_exact(prompt)


def check_desktop(vm, prompt, monitor, password):
    check(vm, prompt, "for i in $(seq 1 90); do "
                      "grep -Fq 'Prompt greeter with' /var/log/lightdm/lightdm.log 2>/dev/null && exit 0; "
                      "sleep 1; done; exit 1")
    time.sleep(2)
    monitor_command(*monitor, "send-key", keys=[{"type": "qcode", "data": "ctrl"}, {"type": "qcode", "data": "a"}])
    time.sleep(0.2)
    for key in [*password, "ret"]:
        monitor_command(*monitor, "send-key", keys=[{"type": "qcode", "data": key}], **{"hold-time": 80})
        time.sleep(0.2)
    check(vm, prompt, "for i in $(seq 1 120); do "
          "pgrep -u juniper -x xfdesktop >/dev/null && pgrep -u juniper -x xfce4-panel >/dev/null && exit 0; "
          "sleep 1; done; tail -40 /var/log/lightdm/lightdm.log; exit 1", timeout=180)
    monitor_command(*monitor, "screendump", filename="upgraded-desktop.ppm")


def overlay(image, disk, image_format):
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", image_format, "-b", image, disk], check=True)


installed_packages = "xbps-query -l | awk '$1 == \"ii\" {print $2}' | LC_ALL=C sort"


def check_profile(vm, prompt, desktop):
    if desktop:
        check(vm, prompt, "xbps-query -p pkgver juniper-desktop-xfce && test -L /var/service/lightdm")
    else:
        check(vm, prompt, "! xbps-query -p pkgver juniper-desktop-xfce && test ! -e /var/service/lightdm")


def check_cold_boot(vm, prompt, kernel, username, desktop):
    check(vm, prompt, boot_config)
    check(vm, prompt, f'test "$(uname -r)" = {quote(kernel)} && grub-script-check /boot/grub/grub.cfg')
    check(vm, prompt, no_medium)
    check_profile(vm, prompt, desktop)
    check(vm, prompt, "sha256sum --strict -c /root/pre-upgrade.sha256 && "
                      f"getent passwd {username} | cmp /root/pre-upgrade-user -")


def verify_boots(args, disk, backup, backup_variables, *, expected, new_kernel, username, password, root_password):
    desktop = args.profile == "xfce"
    # A fresh OVMF variable store proves the standard ESP fallback path boots.
    variables = args.output / "0.3-cold-boot-vars.fd"
    shutil.copyfile(args.vars, variables)
    with guest(args, "0.3-cold-boot", disk, variables, desktop=desktop) as (vm, monitor):
        prompt, message = login(vm, custom_hostname, "0.3", root_password)
        check_cold_boot(vm, prompt, new_kernel, username, desktop)
        actual_inventory = check(vm, prompt, installed_packages).splitlines()
        baseline_inventory = check(vm, prompt, "cat /root/pre-upgrade-packages").splitlines()
        if set(actual_inventory) - set(baseline_inventory) != set(expected):
            raise RuntimeError("Installed inventory differs from the authenticated plan.")
        if {package.rsplit("-", 1)[0] for package in actual_inventory} != {
                package.rsplit("-", 1)[0] for package in baseline_inventory}:
            raise RuntimeError("The upgrade added or removed installed package names.")
        (args.output / "installed-packages.txt").write_text("\n".join(actual_inventory) + "\n")
        check(vm, prompt, "openssl version && sha256sum /boot/efi/EFI/BOOT/BOOTX64.EFI")
        check_login(vm, username, password)
        relogin_as_root(vm, prompt, root_password)
        vm.sendline("stty -echo")
        vm.expect_exact(prompt)
        if desktop:
            assert f"Juniper Linux 0.3\nHostname: {custom_hostname}\nKernel: {new_kernel}" in message, message
            check_desktop(vm, prompt, monitor, password)
        else:
            assert message.count("Local administrator message") == 1, message
            check(vm, prompt, 'test "$(stat -c %a /etc/motd)" = 640')

    restored = args.output / "restored.qcow2"
    restored_variables = args.output / "restored-vars.fd"
    overlay(backup, restored, "qcow2")
    shutil.copyfile(backup_variables, restored_variables)
    with guest(args, "0.2-restored", restored, restored_variables) as (vm, _):
        prompt, _ = login(vm, custom_hostname, "0.2", root_password)
        check_cold_boot(vm, prompt, old_kernel, username, desktop)
        check(vm, prompt, f"{installed_packages} | cmp /root/pre-upgrade-packages -")
        check_login(vm, username, password)
        relogin_as_root(vm, prompt, root_password)
    print(f"Passed authenticated offline 0.2-to-0.3 {args.profile} upgrade and 0.2 backup recovery.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("cli", "xfce"))
    parser.add_argument("image", type=Path, help="fresh historical Juniper 0.2 image directory")
    parser.add_argument("medium", type=Path, help="read-only JUNIPER_UPGRADE ISO")
    parser.add_argument("public_key", type=Path, help="independently trusted PEM public key")
    parser.add_argument("trusted_plist", type=Path, help="public key plist installed in the historical image")
    parser.add_argument("output", type=Path, help="new private QA directory")
    parser.add_argument("--code", type=Path, default=Path("/usr/share/OVMF/OVMF_CODE.fd"))
    parser.add_argument("--vars", type=Path, default=Path("/usr/share/OVMF/OVMF_VARS.fd"))
    parser.add_argument("--expect", metavar="PKGVER", nargs="+", required=True, help="complete expected upgrade plan")
    args = parser.parse_args()
    for parameter in ("image", "medium", "code", "vars", "trusted_plist"):
        setattr(args, parameter, getattr(args, parameter).resolve(strict=True))
    image = (args.image / "juniper.raw").resolve(strict=True)
    if not all(path.is_file() for path in (image, args.medium, args.code, args.vars)):
        parser.error("only regular VM image and firmware files are allowed")
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){15}[0-9a-f]{2}\.plist", args.trusted_plist.name):
        parser.error("the XBPS trust plist filename must contain its fingerprint")
    public = args.public_key.read_bytes()
    trust = args.trusted_plist.read_bytes()
    if plistlib.loads(trust)["public-key"] != public:
        parser.error("the historical trust plist and independently trusted PEM differ")
    args.trust_digest = hashlib.sha256(trust).hexdigest()
    args.public_base64 = base64.b64encode(public).decode("ascii")
    expected = args.expect
    new_kernel = [package.removeprefix("linux6.12-") for package in expected if package.startswith("linux6.12-")]
    if len(new_kernel) != 1 or new_kernel[0] == old_kernel or "juniper-release-0.3_1" not in expected:
        parser.error("the expected plan must include Juniper 0.3 and a changed linux6.12 kernel")
    os.umask(0o077)
    args.output = args.output.resolve()
    args.output.mkdir(mode=0o700)
    disk = args.output / "upgrade.qcow2"
    variables = args.output / "upgrade-vars.fd"
    overlay(image, disk, "raw")
    shutil.copyfile(args.vars, variables)
    root_password = (args.image / "console-password").read_text().strip()
    desktop = args.profile == "xfce"
    username = "juniper" if desktop else "cedarqa"
    password = (args.image / "desktop-password").read_text().strip() if desktop else secrets.token_hex(12)
    if not re.fullmatch(r"[a-f0-9]+", password):
        parser.error("the fixture uses a hexadecimal guest password")
    (args.output / "test-user-password").write_text(password + "\n")
    user_files = f"/home/{username}/Documents/local.txt /home/{username}/.config/fastfetch/config.jsonc"
    config = "/etc/hostname /etc/rc.local /etc/fstab /etc/default/grub /etc/xbps.d/00-repository-main.conf"
    if not desktop:
        config += " /etc/motd /etc/runit/1"
    with guest(args, "0.2-before-backup", disk, variables) as (vm, _):
        prompt, _ = login(vm, "juniper", "0.2", root_password)
        check(vm, prompt, f"{boot_config} && test \"$(uname -r)\" = {old_kernel}")
        check_profile(vm, prompt, desktop)
        if not desktop:
            check(vm, prompt, f"useradd -m -s /bin/bash {username} && "
                              f"printf '%s:%s\\n' {username} {password} | chpasswd -c SHA512")
            check(vm, prompt, r"""printf '%s\n' 'Local administrator message' > /etc/motd && chmod 640 /etc/motd &&
                printf '\n%s\n' 'msg "Keeping local startup policy"' >> /etc/runit/1""")
        check(vm, prompt, fr"""printf '%s\n' {custom_hostname} > /etc/hostname &&
            printf '\n%s\n' '# Local rc policy' >> /etc/rc.local &&
            runuser -u {username} -- mkdir -p /home/{username}/Documents /home/{username}/.config/fastfetch &&
            printf '%s\n' 'Home data before upgrade' | runuser -u {username} -- tee /home/{username}/Documents/local.txt &&
            printf '%s\n' '{{"logo":{{"type":"none"}},"modules":[{{"type":"custom","format":"JUNIPER_LOCAL_CONFIG"}}]}}' |
            runuser -u {username} -- tee /home/{username}/.config/fastfetch/config.jsonc &&
            sha256sum {config} {user_files} > /root/pre-upgrade.sha256 &&
            getent passwd {username} > /root/pre-upgrade-user &&
            {installed_packages} > /root/pre-upgrade-packages""")
        check(vm, prompt, f"hostname {custom_hostname}")
        check_login(vm, username, password)
        relogin_as_root(vm, f"[root@{custom_hostname} ~]# ", root_password)

    backup = args.output / "backup.qcow2"
    backup_variables = args.output / "backup-vars.fd"
    subprocess.run(["qemu-img", "convert", "-q", "-O", "qcow2", disk, backup], check=True)
    subprocess.run(["qemu-img", "check", "-q", backup], check=True)
    shutil.copyfile(variables, backup_variables)

    with guest(args, "0.2-upgrade", disk, variables, medium=True) as (vm, _):
        prompt, _ = login(vm, custom_hostname, "0.2", root_password)
        check(vm, prompt, 'sha256sum --strict -c /root/pre-upgrade.sha256')
        plan_and_upgrade(vm, prompt, args, expected)

    verify_boots(args, disk, backup, backup_variables, expected=expected, new_kernel=new_kernel[0],
                 username=username, password=password, root_password=root_password)


if __name__ == "__main__":
    main()
