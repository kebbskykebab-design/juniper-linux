#!/usr/bin/env python3
"""Check an actual LightDM login or migrate an earlier Juniper disk on a private overlay."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import pexpect
from pexpect.fdpexpect import fdspawn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("desktop", "migration", "inherited-hostname"))
parser.add_argument("image", type=Path)
parser.add_argument("repository", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
project = Path(__file__).resolve().parents[1]
release_revision = int(next(line.split("=", 1)[1] for line in
    (project / "packages/base/juniper-release/template").read_text().splitlines()
    if line.startswith("revision=")))
version = (project / "rootfs/usr/share/juniper/version").read_text().strip()
out = args.output.resolve()
out.mkdir(mode=0o700)
password = (args.image / "console-password").read_text().strip()
disk = out / "test.qcow2"
subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b",
                (args.image / "juniper.raw").resolve(), disk], check=True)
extra = []
if args.mode != "desktop":
    media = out / "packages.iso"
    subprocess.run(["genisoimage", "-quiet", "-R", "-o", media, args.repository / "r1"], check=True)
    extra = ["-drive", f"file={media},media=cdrom,format=raw,readonly=on"]


def check(vm, cmd, timeout=120):
    vm.sendline(f"({cmd}); printf '\\nRESULT=%d\\n' \"$?\"")
    vm.expect(r"\nRESULT=(\d+)\r*\n", timeout=timeout)
    if vm.match.group(1) != "0":
        raise RuntimeError(f"{cmd}\n{vm.before[-1600:]}")


def monitor_response(reader):
    reader.expect_exact("\r\n", timeout=15)
    return json.loads(reader.before)


def monitor_command(writer, reader, command, **arguments):
    writer.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
    while True:
        response = monitor_response(reader)
        if "event" in response:
            continue
        if "error" in response:
            raise RuntimeError(f"QEMU {command} failed: {response['error']}")
        return


def screen(writer, reader, name, theme_color):
    from PIL import Image
    path = out / (name + ".ppm")
    expected_colors = [(238, 216, 170), (44, 89, 86), (20, 47, 49), theme_color]
    for _ in range(15):
        monitor_command(writer, reader, "screendump", filename=str(path))
        with Image.open(path) as shot:
            rgb = shot.convert("RGB")
            pixels = {color: count for count, color in rgb.getcolors(shot.width * shot.height)}
        missing = [color for color in expected_colors if pixels.get(color, 0) < 150]
        if not missing:
            return
        time.sleep(1)
    raise AssertionError(f"{name} never rendered the expected colors {missing}")


for boot in (1, 2):
    nvram = out / f"vars-{boot}.fd"
    shutil.copyfile("/usr/share/OVMF/OVMF_VARS.fd", nvram)
    cmd = ["-machine", "q35,accel=kvm:tcg", "-m", "1536", "-smp", "2", "-vga", "std",
           "-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE.fd",
           "-drive", f"if=pflash,format=raw,file={nvram}", "-drive", f"if=virtio,format=qcow2,file={disk}",
           "-display", "none", "-nic", "none", "-no-reboot", "-monitor", "none", "-serial", "stdio", *extra]
    with ExitStack() as stack:
        if args.mode == "desktop":
            # A private QMP pipe supplies virtual keypresses and framebuffer captures.
            pipe = out / f"monitor-{boot}"
            tx, rx = pipe.with_suffix(".in"), pipe.with_suffix(".out")
            for fifo in (tx, rx):
                os.mkfifo(fifo, 0o600)
            writer = stack.enter_context(os.fdopen(os.open(tx, os.O_RDWR), "w", buffering=1))
            recv = stack.enter_context(os.fdopen(os.open(rx, os.O_RDWR), "rb", buffering=0))
            reader = fdspawn(recv, encoding="utf-8")
            cmd.extend(["-qmp", f"pipe:{pipe}"])
        log = stack.enter_context((out / f"boot-{boot}.log").open("x"))
        vm = stack.enter_context(pexpect.spawn("qemu-system-x86_64", cmd, cwd=str(out),
                                 encoding="utf-8", codec_errors="replace", timeout=360))
        vm.logfile_read = log
        if args.mode == "desktop":
            assert "QMP" in monitor_response(reader)
            monitor_command(writer, reader, "qmp_capabilities")
        if boot == 2 or args.mode == "desktop":
            vm.expect_exact("Welcome to Juniper Linux!")
            assert "Welcome to Void" not in vm.before, vm.before
        host = "cedar" if args.mode == "migration" and boot == 2 else "juniper"
        vm.expect_exact(host + " login: ")
        vm.sendline("root")
        vm.expect_exact("Password: ")
        vm.sendline(password)
        if args.mode == "desktop" or boot == 2:
            vm.expect_exact(f"[root@{host} ~]# ")
        else:
            vm.expect(r"# ")
        vm.sendline("stty -echo")
        if args.mode == "desktop":
            check(vm, f"""test "$(hostname)" = juniper && grep -Fxq juniper /etc/hostname &&
                         grep -Fxq 'nohook hostname' /etc/dhcpcd.conf &&
                         . /etc/os-release && test "$ID/$VERSION_ID" = juniper/{version}""")
            check(vm, "for i in $(seq 1 100); do pgrep -f '^/usr/sbin/lightdm-gtk-greeter|^lightdm-gtk-greeter|^/usr/bin/lightdm-gtk-greeter' >/dev/null && exit 0; sleep 1; done; exit 1")
            check(vm, "lightdm --show-config 2>&1 | grep -F user-session=juniper-xfce")
            # The fresh image has one selectable unprivileged user. Type into
            # the real GTK greeter through the virtual keyboard.
            screen(writer, reader, "greeter" if boot == 1 else "greeter-reboot", (142, 215, 172))
            time.sleep(1)
            secret = (args.image / "desktop-password").read_text().strip()
            assert secret.isalnum()
            for key in [*secret, "ret"]:
                monitor_command(writer, reader, "send-key", keys=[{"type": "qcode", "data": key}],
                                **{"hold-time": 60})
                time.sleep(.12)
            check(vm, "for i in $(seq 1 120); do pgrep -u juniper -x xfdesktop >/dev/null && pgrep -u juniper -x xfce4-panel >/dev/null && exit 0; sleep 1; done; tail -40 /var/log/lightdm/lightdm.log; exit 1", 180)
            session = r"""pid=$(pgrep -u juniper -x xfdesktop | head -1)
                for name in DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS XDG_CURRENT_DESKTOP XDG_CONFIG_DIRS; do
                    value=$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n "s/^$name=//p")
                    [ -z "$value" ] || export "$name=$value"
                done
                """
            xfconf = session + """
                xfconf() { runuser -u juniper -m -- xfconf-query "$@"; }
                wallpaper=$(xfconf -c xfce4-desktop -l | grep '/last-image$' | head -1)
                test -n "$wallpaper" || exit 1
                """
            if boot == 1:
                check(vm, xfconf + """
                    xfconf -c xfce4-desktop -p "$wallpaper" | grep -Fx /usr/share/backgrounds/juniper/juniper.jpg &&
                    xfconf -c xsettings -p /Net/ThemeName | grep -Fx Juniper &&
                    xfconf -c xfce4-panel -p /plugins/plugin-1/button-title | grep -Fx Juniper""")
                time.sleep(5)
                screen(writer, reader, "desktop", (23, 44, 48))
                check(vm, session + r"""
                    cd /home/juniper && . /etc/os-release &&
                    runuser -u juniper -- xfce4-terminal --disable-server --execute bash -ic '
                        printf "%s\n" "${PS1@P}" > .qa-prompt &&
                        fastfetch --pipe true --logo none > .qa-fastfetch &&
                        juniper-fetch pfetch > .qa-pfetch &&
                        pfetch > .qa-pfetch-native
                    ' &&
                    cat .qa-prompt .qa-fastfetch &&
                    grep -Fxq '[juniper@juniper ~]$ ' .qa-prompt &&
                    grep -Fq 'juniper@juniper' .qa-fastfetch &&
                    grep -Fq "OS: $PRETTY_NAME" .qa-fastfetch &&
                    grep -Eiq '^Desktop Environment: +Xfce' .qa-fastfetch &&
                    grep -Eiq '^Window Manager: +Xfwm4' .qa-fastfetch &&
                    sed -i -E $'s/\e\\[[0-9;?]*[[:alpha:]]//g' .qa-pfetch &&
                    cat .qa-pfetch &&
                    grep -Fq 'juniper@juniper' .qa-pfetch &&
                    grep -Fq "os: $PRETTY_NAME" .qa-pfetch &&
                    grep -Fq 'juniper@juniper' .qa-pfetch-native &&
                    grep -Fq "os: $PRETTY_NAME" .qa-pfetch-native &&
                    head -n "$(wc -l < /usr/share/juniper/logo-small.txt)" .qa-pfetch-native |
                        cmp - /usr/share/juniper/logo-small.txt""")
                check(vm, xfconf + """
                    xfconf -c xfce4-desktop -p "$wallpaper" -s /usr/share/backgrounds/xfce/xfce-teal.svg &&
                    xfconf -c xsettings -p /Net/ThemeName -s Adwaita""")
                check(vm, r"""runuser -u juniper -- sh -c 'mkdir -p "$HOME/.config/fastfetch"' &&
                    printf '%s\n' '{"logo":{"type":"none"},"modules":[{"type":"custom","format":"LOCAL_FETCH_CONFIG"}]}' |
                    runuser -u juniper -- sh -c 'cat > "$HOME/.config/fastfetch/config.jsonc"'""")
            else:
                check(vm, xfconf + """
                    xfconf -c xfce4-desktop -p "$wallpaper" | grep -Fx /usr/share/backgrounds/xfce/xfce-teal.svg &&
                    xfconf -c xsettings -p /Net/ThemeName | grep -Fx Adwaita""")
                check(vm, session + """
                    runuser -u juniper -- fastfetch --pipe true | grep -Fxq LOCAL_FETCH_CONFIG""")
        elif args.mode == "inherited-hostname":
            if boot == 1:
                check(vm, """mount -o ro /dev/sr0 /mnt &&
                             printf '%s\\n' void > /etc/hostname && chmod 640 /etc/hostname &&
                             xbps-install -i -R /mnt -y juniper-branding juniper-base-files &&
                             grep -Fxq void /etc/hostname &&
                             juniper-migrate-hostname --inherited-void-default &&
                             test "$(stat -c %a /etc/hostname)" = 640 && grep -Fxq juniper /etc/hostname &&
                             printf '%s\\n' void-live > /etc/hostname &&
                             juniper-migrate-hostname --inherited-void-default &&
                             ! juniper-migrate-hostname --inherited-void-default""")
            else:
                check(vm, f"""test "$(hostname)" = juniper && grep -Fxq juniper /etc/hostname &&
                             test "$(stat -c %a /etc/hostname)" = 640 &&
                             test "${{PS1@P}}" = '[root@juniper ~]# ' &&
                             test "$(xbps-query -p pkgver juniper-release)" = juniper-release-{version}_{release_revision}""")
        elif boot == 1:
            check(vm, """mount -o ro /dev/sr0 /mnt && cp -p /etc/runit/1 /root/stock-stage1 &&
                         echo '# local stage 1' >> /etc/runit/1 && sha256sum /etc/runit/1 > /root/stage1.sha &&
                         ! xbps-install -i -R /mnt -y runit-void > /tmp/guard.log 2>&1 &&
                         grep -F 'Upgrade stopped' /tmp/guard.log && sha256sum -c /root/stage1.sha &&
                         cp -p /root/stock-stage1 /etc/runit/1""")
            check(vm, r"""echo cedar > /etc/hostname &&
                         echo '# local boot command' >> /etc/rc.local &&
                         echo 'Local administrator message' > /etc/motd &&
                         printf '%s\n\n' 'Void \r (\n) (\l)' > /etc/issue &&
                         useradd -m -s /bin/bash localqa &&
                         runuser -u localqa -- sh -c 'mkdir -p "$HOME/.config/fastfetch"' &&
                         printf '%s\n' '{"logo":{"type":"none"},"modules":[]}' |
                         runuser -u localqa -- sh -c 'cat > "$HOME/.config/fastfetch/config.jsonc"' &&
                         echo "PS1='local-prompt> '" >> /home/localqa/.bashrc &&
                         sha256sum /etc/hostname /etc/rc.local /etc/motd /home/localqa/.bashrc \
                             /home/localqa/.config/fastfetch/config.jsonc > /root/before &&
                         xbps-install -i -R /mnt -y juniper-branding juniper-base-files runit-void grub efibootmgr &&
                         ! juniper-migrate-hostname --inherited-void-default &&
                         sha256sum -c /root/before &&
                         grep -Fx '\S{PRETTY_NAME} (\n) (\l)' /etc/issue &&
                         grep -Fx 'GRUB_DISTRIBUTOR="Juniper"' /etc/default/grub &&
                         grep -F 'Welcome to Juniper Linux!' /etc/runit/1""")
        else:
            check(vm, f"""sha256sum -c /root/before && test "$(hostname)" = cedar &&
                         test "${{PS1@P}}" = '[root@cedar ~]# ' &&
                         test "$(xbps-query -p pkgver juniper-release)" = juniper-release-{version}_{release_revision}""")
            vm.sendline("su --login localqa")
            vm.expect_exact("local-prompt> ")
            check(vm, 'test "$(id -un)@$(hostname)" = localqa@cedar')
            vm.sendline("exit")
            vm.expect_exact("[root@cedar ~]# ")
        vm.sendline("poweroff")
        vm.expect(pexpect.EOF, timeout=180)
        vm.close()
        assert vm.exitstatus == 0
print(f"Passed {args.mode} VM acceptance.")
