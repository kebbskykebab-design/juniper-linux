#!/usr/bin/env python3
"""Boot through OVMF, exercise a signed upgrade, and cold-boot the same overlay."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from shlex import quote
import shutil
import subprocess
import threading
from zipfile import ZipFile
import pexpect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("image_dir", type=Path)
parser.add_argument("repo_dir", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--kernel-cache", type=Path, help="test kernel installation, removal and a third cold boot")
parser.add_argument("--fetch-cache", type=Path, help="test all fetch backends with the inputs in tests/fetch-x86_64.sha256")
parser.add_argument("--code", type=Path, default="/usr/share/OVMF/OVMF_CODE.fd")
parser.add_argument("--vars", type=Path, default="/usr/share/OVMF/OVMF_VARS.fd")
args = parser.parse_args()
out = args.output.resolve()
out.mkdir(mode=0o700)
project = Path(__file__).resolve().parents[1]
release_revision = int(next(line.split("=", 1)[1] for line in
    (project / "packages/base/juniper-release/template").read_text().splitlines()
    if line.startswith("revision=")))
version = (project / "rootfs/usr/share/juniper/version").read_text().strip()
pretty_name = f"Juniper Linux {version}"
full_logo = (project / "rootfs/usr/share/juniper/logo.txt").read_bytes()
compact_logo = subprocess.check_output(["awk", "-f",
    project / "packages/base/juniper-branding/files/small-logo.awk"], input=full_logo).decode().splitlines()
installer = (args.image_dir / "installer.log").read_bytes().replace(b"\r", b"")
for expected in [full_logo, f"{pretty_name} installer".encode(),
                 f"[Juniper installer] {pretty_name} installation complete".encode()]:
    assert expected in installer, expected

password = (args.image_dir / "console-password").read_text().strip()
disk = out / "test.qcow2"
subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b",
                (args.image_dir / "juniper.raw").resolve(), disk], check=True)

public = out / "http"
public.mkdir()
shutil.copytree(args.repo_dir / "r2", public / "current")
# The negative test serves a damaged archive solely from this private fixture.
archive = public / "current" / f"juniper-release-{version}_{release_revision + 1}.noarch.xbps"
with archive.open("r+b") as package:
    first = package.read(1)
    package.seek(0)
    package.write(bytes([first[0] ^ 1]))


def check(vm, command, timeout=120):
    vm.sendline(f"({command}); printf '\\nCHECK=%s\\n' \"$?\"")
    vm.expect(r"\nCHECK=(\d+)\r*\n", timeout=timeout)
    if vm.match.group(1) != "0":
        raise RuntimeError(f"Guest check failed: {command}\n{vm.before[-1200:]}")


def revision(vm, number):
    check(vm, f"""test "$(xbps-query -p pkgver juniper-release)" = juniper-release-{version}_{number} &&
                  test "$(cat /usr/share/juniper/package-revision)" = {number} &&
                  . /etc/os-release && test "$ID/$VERSION_ID" = juniper/{version}""")


seed = out / "boot-fixtures"
seed.mkdir()
shutil.copyfile(project / "tests/fetch-output.sh", seed / "fetch-output.sh")
fetch_check = "sh /mnt/fetch-output.sh"
if args.fetch_cache:
    lock = project / "tests/fetch-x86_64.sha256"
    subprocess.run(["sha256sum", "--strict", "-c", lock], cwd=args.fetch_cache, check=True)
    tools = seed / "bin"
    tools.mkdir()
    for name in ("neofetch", "screenfetch"):
        shutil.copyfile(args.fetch_cache / name, tools / name)
    with ZipFile(args.fetch_cache / "hyfetch-2.1.1-py3-none-manylinux_2_31_x86_64.whl") as wheel:
        (tools / "hyfetch").write_bytes(wheel.read("hyfetch/rust/hyfetch"))
        (tools / "neowofetch").write_bytes(wheel.read("hyfetch/scripts/neowofetch"))
    for tool in tools.iterdir():
        tool.chmod(0o755)
    fetch_check = 'PATH="/mnt/bin:$PATH" sh /mnt/fetch-output.sh --all'
if args.kernel_cache:
    lock = project / "tests/kernel-x86_64.sha256"
    subprocess.run(["sha256sum", "-c", lock], cwd=args.kernel_cache / "packages", check=True)
    _, filename = lock.read_text().split()
    kernel = seed / filename
    shutil.copyfile(args.kernel_cache / "packages" / filename, kernel)
    subprocess.run([args.repo_dir.resolve() / "tools/usr/bin/xbps-rindex", "-a", kernel], check=True)
media = out / "boot-fixtures.iso"
subprocess.run(["genisoimage", "-quiet", "-R", "-o", media, seed], check=True)

handler = partial(SimpleHTTPRequestHandler, directory=public)
with ThreadingHTTPServer(("127.0.0.1", 18080), handler) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for boot in range(1, 4 if args.kernel_cache else 3):
        nvram = out / f"vars-{boot}.fd"
        shutil.copyfile(args.vars, nvram)
        cmd = ["-machine", "q35,accel=kvm:tcg", "-m", "1024", "-smp", "2",
               "-drive", f"if=pflash,format=raw,readonly=on,file={args.code}",
               "-drive", f"if=pflash,format=raw,file={nvram}",
               "-drive", f"if=virtio,format=qcow2,file={disk}",
               "-nic", "user,model=virtio-net-pci", "-display", "none",
               "-monitor", "none", "-serial", "stdio", "-no-reboot",
               "-drive", f"file={media},media=cdrom,format=raw,readonly=on"]
        with (out / f"boot-{boot}.log").open("x") as log, pexpect.spawn(
                "qemu-system-x86_64", cmd, encoding="utf-8", codec_errors="replace",
                timeout=300) as vm:
            vm.logfile_read = log
            vm.expect_exact("Juniper GNU/Linux")
            vm.expect_exact("Welcome to Juniper Linux!")
            assert "Welcome to Void" not in vm.before, vm.before
            vm.expect_exact(f"{pretty_name} (juniper) (ttyS0)")
            vm.expect("juniper login: ")
            vm.sendline("root")
            vm.expect("Password: ")
            vm.sendline(password)
            vm.expect_exact("[root@juniper ~]# ")
            login = vm.before.replace("\r", "").splitlines()
            assert login.count(pretty_name) == 1, login
            title = login.index(pretty_name)
            assert login[title - len(compact_logo) - 1:title] == [*compact_logo, ""], login
            assert login[title + 1] == "Hostname: juniper", login
            kernel = re.fullmatch(r"Kernel: (\S+)", login[title + 2])
            assert kernel is not None, login
            assert login[title + 3] == "Architecture: x86_64", login
            assert re.fullmatch(r"Uptime: \d+d \d+h \d+m", login[title + 4]), login
            vm.sendline("stty -echo")
            check(vm, f'test "$(uname -r)" = {quote(kernel[1])}')
            check(vm, """test "$(id -u)" = 0 && test "$(uname -m)" = x86_64 &&
                         test "$(hostname)" = juniper && grep -Fxq juniper /etc/hostname &&
                         grep -Fxq 'nohook hostname' /etc/dhcpcd.conf &&
                         test -d /sys/firmware/efi && test "$(cat /proc/1/comm)" = runit &&
                         test "$(findmnt -no FSTYPE /)" = ext4 &&
                         test "$(findmnt -no FSTYPE /boot/efi)" = vfat &&
                         test -s /boot/efi/EFI/BOOT/BOOTX64.EFI &&
                         ! xbps-query -p pkgver juniper-desktop-xfce &&
                         getconf GNU_LIBC_VERSION | grep -q '^glibc '""")
            revision(vm, release_revision if boot == 1 else release_revision + 1)
            check(vm, r""". /etc/os-release && test "$ID_LIKE" = void &&
                         fastfetch --pipe false > /tmp/fetch-output &&
                         sed -i -E $'s/\e\\[[0-9;?]*[[:alpha:]]//g' /tmp/fetch-output &&
                         cat /tmp/fetch-output &&
                         grep -Fq "OS: $PRETTY_NAME" /tmp/fetch-output &&
                         grep -Fq "root@$(hostname)" /tmp/fetch-output &&
                         for label in Kernel Uptime Shell CPU Memory; do
                             grep -Eq "(^|[[:space:]])$label: +[^[:space:]]" /tmp/fetch-output || exit 1
                         done &&
                         while IFS= read -r row; do
                             grep -Fq "$row" /tmp/fetch-output || exit 1
                         done < /usr/share/juniper/logo.txt""")
            check(vm, """grub-script-check /boot/grub/grub.cfg &&
                         grep -Fq 'Juniper GNU/Linux' /boot/grub/grub.cfg &&
                         grep -Fq "root=UUID=$(findmnt -no UUID /)" /boot/grub/grub.cfg &&
                         grep -Fxq 'MODIFY_EFI_ENTRIES=0' /etc/default/efibootmgr-kernel-hook""")
            check(vm, f"""test "$(lsb_release -si)" = juniper &&
                         test "$(lsb_release -sr)" = {version} &&
                         test "$(stat -c %a /root)" = 750 &&
                         test "$(stat -c %a /tmp)" = 1777 &&
                         test "$(stat -c %a /var/tmp)" = 1777 &&
                         test "$(readlink /var/run)" = ../run &&
                         test "$(readlink /usr/lib64)" = lib &&
                         test "$(getent group kvm | cut -d: -f3)" = 24 &&
                         test "$(getent group sgx | cut -d: -f3)" = 28 &&
                         xbps-query -o /usr/share/juniper/logo.txt | grep -q '^juniper-release-'""")
            if boot == 1:
                check(vm, "mount -o ro /dev/sr0 /mnt && useradd -m -s /bin/bash cliqa")
                vm.sendline("su --login cliqa")
                vm.expect_exact("[cliqa@juniper ~]$ ")
                check(vm, fetch_check)
                check(vm, r""". /etc/os-release &&
                             test "$(id -un)@$(hostname)" = cliqa@juniper &&
                             script -qec juniper-fetch /dev/null > compact-fastfetch &&
                             juniper-fetch pfetch > compact-pfetch &&
                             compact=/usr/share/juniper/logo-small.txt &&
                             test "$(wc -L < "$compact")" -lt "$(wc -L < /usr/share/juniper/logo.txt)" &&
                             for output in compact-fastfetch compact-pfetch; do
                                 sed -i -E $'s/\e\\[[0-9;?]*[[:alpha:]]//g' "$output" &&
                                 cat "$output" &&
                                 grep -Fq "$PRETTY_NAME" "$output" &&
                                 grep -Fq "$(id -un)@$(hostname)" "$output" || exit 1
                                 while IFS= read -r row; do
                                     grep -Fq "$row" "$output" || exit 1
                                 done < "$compact"
                             done &&
                             grep -Fq "os: $PRETTY_NAME" compact-pfetch &&
                             ! command -v screenfetch &&
                             { juniper-fetch screenfetch > optional-output 2> optional-error; test "$?" = 127; } &&
                             test ! -s optional-output &&
                             grep -Fxq 'juniper-fetch: screenfetch is not installed' optional-error""")
                vm.sendline("exit")
                vm.expect_exact("[root@juniper ~]# ")
                check(vm, "umount /mnt")
                # Test an explicit optional EFI entry in the disposable NVRAM.
                check(vm, r"""mountpoint -q /sys/firmware/efi/efivars || mount -t efivarfs efivarfs /sys/firmware/efi/efivars
                             efibootmgr --create-only --disk /dev/vda --part 1 --label 'Juniper Linux' --loader '\EFI\BOOT\BOOTX64.EFI' &&
                             entry=$(efibootmgr -v | grep 'Juniper Linux' | grep -Fi 'BOOTX64.EFI' | head -1 | cut -c5-8) &&
                             test -n "$entry" && efibootmgr -b "$entry" -B""")
                check(vm, "xbps-query -o /usr/lib/os-release | grep -q '^juniper-base-files-'")
                check(vm, "xbps-query -o /etc/os-release | grep -q '^juniper-base-files-'")
                check(vm, "for i in $(seq 1 30); do ip route | grep -q '^default' && exit 0; sleep 1; done; exit 1")
                check(vm, """if xbps-install -Sy juniper-release > /tmp/bad-package.log 2>&1; then exit 1; fi
                             cat /tmp/bad-package.log
                             grep -F 'the RSA signature is not valid' /tmp/bad-package.log""")
                revision(vm, release_revision)
                shutil.copyfile(args.repo_dir / "r2" / archive.name, archive)
                check(vm, "xbps-install -Sy juniper-release")
                revision(vm, release_revision + 1)
            check(vm, 'test "$(xbps-query -p repository juniper-release)" = http://10.0.2.2:18080/current')
            if args.kernel_cache:
                if boot == 1:
                    check(vm, "mount -o ro /dev/sr0 /mnt && xbps-install -i -R /mnt -y linux6.18", 900)
                    check(vm, "grep -q '/vmlinuz-6.18.' /boot/grub/grub.cfg && umount /mnt")
                else:
                    check(vm, 'case "$(uname -r)" in 6.18.*) true ;; *) false ;; esac')
                    if boot == 2:
                        check(vm, "xbps-remove -y linux6.12 && vkpurge rm '6.12.*'", 300)
                    check(vm, "! grep -q '/vmlinuz-6.12.' /boot/grub/grub.cfg")
            vm.sendline("poweroff")
            vm.expect(pexpect.EOF, timeout=120)
            vm.close()
            if vm.exitstatus != 0:
                raise RuntimeError("QEMU did not exit cleanly")
    server.shutdown()
print("Passed UEFI boot, startup, login, Fastfetch, GRUB, identity ownership and signed upgrade checks.")
if args.kernel_cache:
    print("Cold-booted the added kernel and booted again after removing the previous kernel.")
