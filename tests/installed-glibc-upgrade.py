#!/usr/bin/env python3
"""Check the signed 2.41_2 to 2.41_4 runtime and locale update on a disposable disk."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import plistlib
import re
import runpy
import secrets
import shlex
import shutil
import subprocess

qa = runpy.run_path(str(Path(__file__).with_name("offline-upgrade.py")))
packages = ("glibc-2.41_4", "glibc-locales-2.41_4")
runtime_files = [
    "/usr/lib/libc.so.6", "/usr/lib/ld-linux-x86-64.so.2",
    "/usr/lib/gconv/IBM1390.so", "/usr/lib/gconv/IBM1399.so",
    "/usr/lib/gconv/ISO-2022-CN-EXT.so", "/usr/lib/gconv/UHC.so",
    "/usr/lib/locale/C.utf8/LC_CTYPE", "/usr/share/i18n/locales/de_DE",
    "/usr/share/i18n/charmaps/UTF-8.gz",
]


def check_payload(vm, prompt, args):
    observed = []
    for package in packages:
        archive = subprocess.check_output(["bsdtar", "-xOqf", args.medium, f"repo/{package}.x86_64.xbps"])
        metadata = subprocess.run(["bsdtar", "-xOqf", "-", "./files.plist"], input=archive,
                                  stdout=subprocess.PIPE, check=True)
        manifest = plistlib.loads(metadata.stdout)
        files = manifest["files"]
        for start in range(0, len(files), 24):
            batch = files[start:start + 24]
            paths = [entry["file"] for entry in batch]
            actual = qa["check"](vm, prompt, "sha256sum -- " + shlex.join(paths)).splitlines()
            expected = [entry["sha256"] + "  " + entry["file"] for entry in batch]
            if actual != expected:
                raise RuntimeError(f"Installed file checksum differs in {package}: {paths}")
            observed.extend(actual)
        for link in manifest.get("links", []):
            name = shlex.quote(link["file"])
            qa["check"](vm, prompt, f'test -L {name} && test "$(readlink -f -- {name})" = '
                        + shlex.quote(link["target"]))
    (args.output / "installed-payload.sha256").write_text("\n".join(observed) + "\n")


def run(args):
    desktop = args.profile == "xfce"
    hostname = "juniper" if desktop else "cedar-cli"
    root_password = (args.fixtures / "console-password").read_text().strip()
    password = secrets.token_hex(14)
    disk = args.output / "upgrade.qcow2"
    qa["overlay"](args.baseline, disk, "raw")
    variables = args.output / "install-vars.fd"
    shutil.copyfile(args.vars, variables)
    with qa["guest"](args, "apply", disk, variables, medium=True) as (vm, _):
        prompt, _ = qa["login"](vm, hostname, "0.3", root_password)
        check = qa["check"]
        before = set(check(vm, prompt, qa["installed_packages"]).splitlines())
        if not {"glibc-2.41_2", "glibc-locales-2.41_2", "pam-1.7.3_1", "pam-libs-1.7.3_1"} <= before:
            raise RuntimeError("The baseline must contain the previously accepted runtime candidate.")
        check(vm, prompt, r"""
            ! locale -a | grep -Fxq de_DE.utf8 &&
            printf '\n%s\n' 'de_DE.UTF-8 UTF-8' >> /etc/default/libc-locales &&
            sha256sum /etc/default/libc-locales /etc/gai.conf /etc/ld.so.conf /etc/rpc \
                /etc/pam.d/system-auth /usr/lib/libpam.so.0 \
                /home/zz-runtimeqa/runtime-qa.txt > /root/glibc-review.sha256
        """)
        check(vm, prompt, "useradd -m -s /bin/bash glibcqa && " +
              f"printf '%s\\n' {shlex.quote('glibcqa:' + password)} | chpasswd -c SHA512")
        qa["plan_and_upgrade"](vm, prompt, args, packages)

    variables = args.output / "cold-vars.fd"
    shutil.copyfile(args.vars, variables)
    with qa["guest"](args, "cold-boot", disk, variables, desktop=desktop) as (vm, monitor):
        prompt, _ = qa["login"](vm, hostname, "0.3", root_password)
        check(vm, prompt, f'{qa["boot_config"]} && {qa["no_medium"]} && '
              'sha256sum -c /root/glibc-review.sha256 && '
              'test "$(getconf GNU_LIBC_VERSION)" = "glibc 2.41" && '
              'locale -a | grep -Fxq de_DE.utf8 && test "$(LC_ALL=de_DE.UTF-8 locale charmap)" = UTF-8')
        qa["check_profile"](vm, prompt, desktop)
        after = set(check(vm, prompt, qa["installed_packages"]).splitlines())
        if after != (before - {"glibc-2.41_2", "glibc-locales-2.41_2"}) | set(packages):
            raise RuntimeError("The cold-boot inventory differs from the signed two-package transaction.")
        (args.output / "installed.txt").write_text("\n".join(sorted(after)) + "\n")
        check_payload(vm, prompt, args)
        digests = check(vm, prompt, "sha256sum " + " ".join(runtime_files))
        (args.output / "runtime-files.sha256").write_text(digests + "\n")
        if desktop:
            desktop_password = (args.fixtures / "desktop-password").read_text().strip()
            if not re.fullmatch(r"[a-f0-9]+", desktop_password):
                raise ValueError("Invalid disposable desktop password fixture")
            qa["check_desktop"](vm, prompt, monitor, desktop_password)
        vm.sendline("exit")
        vm.expect_exact(f"{hostname} login: ")
        vm.sendline("glibcqa")
        vm.expect_exact("Password: ")
        vm.sendline(password)
        prompt = f"[glibcqa@{hostname} ~]$ "
        vm.expect_exact(prompt)
        vm.sendline("stty -echo")
        vm.expect_exact(prompt)
        check(vm, prompt, 'test "$(id -un)" = glibcqa && getent passwd glibcqa && '
              'test "$(LC_ALL=C.UTF-8 locale charmap)" = UTF-8 && ldd /usr/bin/ls | grep -Fq libc.so.6')
        vm.sendline("exit")
        vm.expect_exact(f"{hostname} login: ")
        vm.sendline("root")
        vm.expect_exact("Password: ")
        vm.sendline(root_password)
        vm.expect_exact(f"[root@{hostname} ~]# ")
    print(f"{args.profile}: authenticated glibc pair, cold boot, locale generation, inventory and login passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("cli", "xfce"))
    parser.add_argument("baseline", type=Path, help="standalone regular raw disk from the prior candidate")
    parser.add_argument("fixtures", type=Path, help="directory with the prior disposable login fixtures")
    parser.add_argument("medium", type=Path)
    parser.add_argument("public_key", type=Path, help="independently held disposable public PEM")
    parser.add_argument("trusted_plist", type=Path)
    parser.add_argument("output", type=Path, help="new directory for overlay and evidence")
    parser.add_argument("--code", type=Path, default=Path("/usr/share/OVMF/OVMF_CODE.fd"))
    parser.add_argument("--vars", type=Path, default=Path("/usr/share/OVMF/OVMF_VARS.fd"))
    args = parser.parse_args()
    for name in ("baseline", "medium", "public_key", "trusted_plist", "code", "vars"):
        path = getattr(args, name).resolve(strict=True)
        if not path.is_file() or "," in str(path):
            parser.error(f"expected a regular file with no commas: {path}")
        setattr(args, name, path)
    if not re.fullmatch(r"(?:[a-f0-9]{2}:){15}[a-f0-9]{2}\.plist", args.trusted_plist.name):
        parser.error("expected a fingerprint-based XBPS trust plist")
    public = args.public_key.read_bytes()
    trust = args.trusted_plist.read_bytes()
    if not public.startswith(b"-----BEGIN PUBLIC KEY-----\n") or plistlib.loads(trust)["public-key"] != public:
        parser.error("the baseline public trust record must match the independent public PEM")
    args.trust_digest = hashlib.sha256(trust).hexdigest()
    args.public_base64 = base64.b64encode(public).decode("ascii")
    args.output = args.output.resolve()
    if "," in str(args.output):
        parser.error("expected an output path with no commas")
    os.umask(0o077)
    args.output.mkdir(mode=0o700)
    run(args)


if __name__ == "__main__":
    main()
