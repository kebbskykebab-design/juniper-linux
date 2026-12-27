#!/usr/bin/env python3
"""Upgrade Juniper 0.2 over signed HTTP and check serial boot and login on a private overlay."""
import argparse
import base64
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import shutil
import subprocess
import threading

import pexpect


def clean(output):
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output).replace("\r", "")


def check(vm, prompt, command, timeout=120):
    vm.sendline(f"({command}); printf '\\nRESULT=%d\\n' \"$?\"")
    vm.expect(r"\nRESULT=(\d+)\r*\n", timeout=timeout)
    if vm.match.group(1) != "0":
        raise RuntimeError(f"Guest check failed: {command}\n{vm.before[-2200:]}")
    output = clean(vm.before).strip()
    vm.expect_exact(prompt)
    return output


def login(vm, hostname, version, password):
    vm.expect_exact(hostname + " login: ")
    startup = clean(vm.before)
    assert startup.count("Welcome to Juniper Linux!") == 1, startup[-3000:]
    assert "Welcome to Void" not in startup
    assert "Initialization complete, running stage 2..." in startup
    assert f"Juniper Linux {version} ({hostname}) (ttyS0)" in startup
    vm.sendline("root")
    vm.expect_exact("Password: ")
    vm.sendline(password)
    prompt = f"[root@{hostname} ~]# "
    vm.expect_exact(prompt)
    output = clean(vm.before)
    vm.sendline("stty -echo")
    vm.expect_exact(prompt)
    return prompt, output


def check_motd(output, logo, version, hostname, kernel, arch):
    expected = (
        f"{logo}\nJuniper Linux {version}\nHostname: {hostname}\n"
        f"Kernel: {kernel}\nArchitecture: {arch}\n"
    )
    assert output.count(expected) == 1, output
    assert output.count("Hostname:") == 1, output
    assert re.search(r"^Uptime: \d+d \d{2}h \d{2}m$", output, re.MULTILINE), output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Juniper 0.2 image directory trusting the test repository key")
    parser.add_argument("repository", type=Path, help="signed Juniper 0.3 XBPS snapshot")
    parser.add_argument("cache", type=Path, help="verified bootstrap cache")
    parser.add_argument("output", type=Path)
    parser.add_argument("--custom-motd", action="store_true", help="exercise administrator MOTD and runit changes")
    parser.add_argument("--xfce", action="store_true", help="check installed Xfce and its LightDM service")
    parser.add_argument("--code", type=Path, default="/usr/share/OVMF/OVMF_CODE.fd")
    parser.add_argument("--vars", type=Path, default="/usr/share/OVMF/OVMF_VARS.fd")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(mode=0o700)
    project = Path(__file__).resolve().parents[1]
    version = "0.3"
    logo = subprocess.check_output(
        ["awk", "-f", project / "packages/base/juniper-branding/files/small-logo.awk",
         project / "rootfs/usr/share/juniper/logo.txt"], text=True,
    )
    lock = project / "bootstrap/x86_64.sha256"
    digest, filename = next(line.split() for line in lock.read_text().splitlines() if "  runit-void-" in line)
    archive = args.cache / "packages" / filename
    with archive.open("rb") as package:
        assert hashlib.file_digest(package, "sha256").hexdigest() == digest
    stock_stage = subprocess.check_output(["bsdtar", "-xOqf", archive, "./etc/runit/1"])
    target_stage = stock_stage.replace(b'Welcome to Void!', b'Welcome to Juniper Linux!')
    custom_stage = target_stage + b'\nmsg "Keeping local startup policy"\n'

    password = (args.image / "console-password").read_text().strip()
    disk = out / "test.qcow2"
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b",
                    (args.image / "juniper.raw").resolve(), disk], check=True)
    handler = partial(SimpleHTTPRequestHandler, directory=args.repository.resolve())
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://10.0.2.2:{server.server_port}"
        for boot, hostname in enumerate(("juniper", "cedar-qa"), start=1):
            nvram = out / f"vars-{boot}.fd"
            shutil.copyfile(args.vars, nvram)
            command = ["-machine", "q35,accel=kvm:tcg", "-m", "1536", "-smp", "2",
                       "-drive", f"if=pflash,format=raw,readonly=on,file={args.code.resolve()}",
                       "-drive", f"if=pflash,format=raw,file={nvram}",
                       "-drive", f"if=virtio,format=qcow2,file={disk}",
                       "-nic", "user,model=virtio-net-pci", "-display", "none", "-monitor", "none",
                       "-serial", "stdio", "-no-reboot"]
            with (out / f"boot-{boot}.log").open("x") as log, pexpect.spawn(
                "qemu-system-x86_64", command, encoding="utf-8", codec_errors="replace", timeout=300
            ) as vm:
                vm.logfile_read = log
                prompt, message = login(vm, hostname, "0.2" if boot == 1 else version, password)
                if boot == 1:
                    assert "Welcome to Juniper Linux!" in message and "Hostname:" not in message
                    check(vm, prompt, r"xbps-query -p pkgver juniper-release | grep -E '^juniper-release-0\.2_[0-9]+$'")
                    stage = base64.b64encode(custom_stage if args.custom_motd else stock_stage).decode("ascii")
                    check(vm, prompt, f"""printf '%s' '{stage}' | base64 -d > /etc/runit/1 &&
                        printf '%s\\n' cedar-qa > /etc/hostname &&
                        printf '%s\\n' '# Local rc policy' >> /etc/rc.local &&
                        sha256sum /etc/hostname /etc/rc.local > /root/local-config.sha256""")
                    if args.custom_motd:
                        check(vm, prompt, "printf '%s\\n' 'Local administrator message' > /etc/motd && chmod 640 /etc/motd")
                    check(vm, prompt, "for i in $(seq 1 30); do ip route | grep -q '^default' && exit 0; sleep 1; done; exit 1")
                    check(vm, prompt, f"xbps-install -i -R {url} -Suy", timeout=300)
                else:
                    kernel = check(vm, prompt, "uname -r")
                    arch = check(vm, prompt, "uname -m")
                    if args.custom_motd:
                        assert message.count("Local administrator message") == 1, message
                        assert "Hostname:" not in message, message
                        check(vm, prompt, "test \"$(stat -c %a /etc/motd)\" = 640")
                    else:
                        check_motd(message, logo, version, hostname, kernel, arch)
                        check(vm, prompt, "test ! -e /etc/motd")
                        for nested in (
                            "bash -lic true",  # Exported once-per-login guard.
                            "env -u JUNIPER_MOTD_SHOWN bash -lc true",  # Noninteractive login shell.
                            "env -u JUNIPER_MOTD_SHOWN bash -lic true > /tmp/juniper-login.out && cat /tmp/juniper-login.out",
                            "touch /root/.hushlogin && env -u JUNIPER_MOTD_SHOWN bash -lic true && rm /root/.hushlogin",
                        ):
                            assert "Hostname:" not in check(vm, prompt, nested), nested
                        output = check(vm, prompt, "hostname cedar-current && /usr/bin/juniper-motd && hostname cedar-qa")
                        assert "Hostname: cedar-current\n" in output, output
                    expected_stage = hashlib.sha256(custom_stage if args.custom_motd else target_stage).hexdigest()
                    check(vm, prompt, f"""sha256sum -c /root/local-config.sha256 &&
                        test "$(hostname)" = cedar-qa &&
                        printf '%s  %s\\n' '{expected_stage}' /etc/runit/1 | sha256sum -c &&
                        test "$(xbps-query -p repository juniper-release)" = '{url}' &&
                        test "$(xbps-query -p repository runit-void)" = '{url}' &&
                        test "$(xbps-query -p pkgver runit-void)" = runit-void-20250212_6 &&
                        . /etc/os-release && test "$ID/$VERSION_ID" = juniper/{version}""")
                    if args.xfce:
                        check(vm, prompt, """xbps-query -p pkgver juniper-desktop-xfce &&
                            test "$(readlink /etc/runit/runsvdir/default/lightdm)" = /etc/sv/lightdm &&
                            lightdm --show-config 2>&1 | grep -F user-session=juniper-xfce""")
                vm.sendline("poweroff")
                vm.expect(pexpect.EOF, timeout=180)
                vm.close()
                if vm.exitstatus != 0:
                    raise RuntimeError("QEMU did not exit cleanly")
        server.shutdown()
    variant = "local MOTD and runit configuration" if args.custom_motd else "dynamic MOTD and stock runit migration"
    profile = "Xfce" if args.xfce else "CLI"
    print(f"Passed signed Juniper 0.2 to {version} {profile} upgrade with {variant} and a custom hostname.")


if __name__ == "__main__":
    main()
