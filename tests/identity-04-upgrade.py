#!/usr/bin/env python3
"""Check the signed 0.3-to-0.4 identity migration on a disposable QEMU overlay."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import plistlib
import re
import runpy
import shlex
import shutil


qa = runpy.run_path(str(Path(__file__).with_name("offline-upgrade.py")))
project = Path(__file__).resolve().parents[1]
old_base = "juniper-base-files-0.146_4"
new_base = "juniper-base-files-0.146_5"
new_release = "juniper-release-0.4_1"


def verify_identity(vm, prompt, output):
    check = qa["check"]
    check(vm, prompt, f"""
        test "$(readlink /etc/os-release)" = ../usr/lib/os-release &&
        . /etc/os-release &&
        test "$ID/$ID_LIKE/$VERSION/$VERSION_ID" = juniper/void/0.4/0.4 &&
        test "$PRETTY_NAME" = 'Juniper Linux 0.4' &&
        test "$(lsb_release -si -sr)" = 'juniper 0.4' &&
        test "$(lsb_release -d -s)" = '"Juniper Linux 0.4"' &&
        xbps-query -o /usr/lib/os-release | grep -Fq '{new_base}' &&
        xbps-query -o /usr/share/juniper/version | grep -Fq '{new_release}' &&
        juniper-motd | grep -Fxq 'Juniper Linux 0.4'
    """)
    expected = {
        "/usr/lib/os-release": project / "rootfs/etc/os-release",
        "/usr/share/juniper/version": project / "rootfs/usr/share/juniper/version",
        "/usr/share/licenses/juniper-base-files/COPYING":
            project / "packages/base/juniper-base-files/files/usr/share/licenses/juniper-base-files/COPYING",
    }
    installed = check(vm, prompt, "sha256sum -- " + shlex.join(expected))
    wanted = "\n".join(f"{hashlib.sha256(source.read_bytes()).hexdigest()}  {path}"
                       for path, source in expected.items())
    if installed != wanted:
        raise RuntimeError("The installed identity or upstream notice differs from the source checkout")
    (output / "identity-files.sha256").write_text(installed + "\n")


def run(args, baseline):
    check = qa["check"]
    desktop = args.profile == "xfce"
    hostname = "juniper" if desktop else "cedar-cli"
    password = (args.image / "console-password").read_text().strip()
    disk = args.output / "upgrade.qcow2"
    qa["overlay"](baseline, disk, "raw")
    variables = args.output / "upgrade-vars.fd"
    shutil.copyfile(args.vars, variables)
    with qa["guest"](args, "apply", disk, variables, medium=True) as (vm, _):
        prompt, _ = qa["login"](vm, hostname, "0.3", password)
        old_release = check(vm, prompt, "xbps-query -p pkgver juniper-release")
        if old_release not in {"juniper-release-0.3_1", "juniper-release-0.3_2"}:
            raise RuntimeError(f"Expected a Juniper 0.3 baseline, found {old_release}")
        check(vm, prompt, f"""test "$(xbps-query -p pkgver juniper-base-files)" = {old_base} &&
            printf '%s\\n' 'Local administrator MOTD for identity QA' > /etc/motd &&
            chmod 640 /etc/motd &&
            printf '\\n%s\\n' '# Local identity QA startup configuration' >> /etc/rc.local &&
            sha256sum /etc/hostname /etc/rc.local /etc/motd > /root/identity-qa.sha256
        """)
        before = set(check(vm, prompt, qa["installed_packages"]).splitlines())
        qa["plan_and_upgrade"](vm, prompt, args, (new_base, new_release))

    variables = args.output / "cold-vars.fd"
    shutil.copyfile(args.vars, variables)
    with qa["guest"](args, "cold-boot", disk, variables, desktop=desktop) as (vm, monitor):
        prompt, message = qa["login"](vm, hostname, "0.4", password)
        if "Local administrator MOTD for identity QA" not in message:
            raise RuntimeError("The login did not display the local MOTD")
        check(vm, prompt, f"""{qa["boot_config"]} && {qa["no_medium"]} &&
            test "$(stat -c %a /etc/motd)" = 640 &&
            sha256sum --strict -c /root/identity-qa.sha256
        """)
        verify_identity(vm, prompt, args.output)
        qa["check_profile"](vm, prompt, desktop)
        installed = check(vm, prompt, qa["installed_packages"])
        if set(installed.splitlines()) != (before - {old_base, old_release}) | {new_base, new_release}:
            raise RuntimeError("The cold-boot package inventory differs from the two-package plan")
        (args.output / "installed.txt").write_text(installed + "\n")
        if desktop:
            desktop_password = (args.image / "desktop-password").read_text().strip()
            if not re.fullmatch(r"[a-f0-9]+", desktop_password):
                raise ValueError("Invalid disposable desktop password fixture")
            qa["check_desktop"](vm, prompt, monitor, desktop_password)
    print(f"{args.profile}: 0.3 to 0.4 signed identity migration, cold boot and local configuration passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("cli", "xfce"))
    parser.add_argument("image", type=Path, help="directory with the regular Juniper 0.3 QA disk and login fixtures")
    parser.add_argument("medium", type=Path, help="signed JUNIPER_UPGRADE test ISO")
    parser.add_argument("public_key", type=Path, help="independently held disposable test signer PEM")
    parser.add_argument("trusted_plist", type=Path, help="matching public plist already installed in the guest")
    parser.add_argument("output", type=Path, help="new directory for the overlay and evidence")
    parser.add_argument("--code", type=Path, default=Path("/usr/share/OVMF/OVMF_CODE.fd"))
    parser.add_argument("--vars", type=Path, default=Path("/usr/share/OVMF/OVMF_VARS.fd"))
    args = parser.parse_args()
    for name in ("medium", "public_key", "trusted_plist", "code", "vars"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    baseline = (args.image / "juniper.raw").resolve(strict=True)
    for path in (baseline, args.medium, args.public_key, args.trusted_plist, args.code, args.vars):
        if not path.is_file() or "," in str(path):
            parser.error(f"Expected a regular file with no commas: {path}")
    if not re.fullmatch(r"(?:[a-f0-9]{2}:){15}[a-f0-9]{2}\.plist", args.trusted_plist.name):
        parser.error("Expected a fingerprint-based XBPS trust plist filename")
    public = args.public_key.read_bytes()
    trust = args.trusted_plist.read_bytes()
    if not public.startswith(b"-----BEGIN PUBLIC KEY-----\n") or plistlib.loads(trust)["public-key"] != public:
        parser.error("The baseline public trust record must match the independent public PEM")
    args.trust_digest = hashlib.sha256(trust).hexdigest()
    args.public_base64 = base64.b64encode(public).decode("ascii")
    args.output = args.output.resolve()
    if "," in str(args.output):
        parser.error("Expected an output path with no commas")
    os.umask(0o077)
    args.output.mkdir(mode=0o700)
    run(args, baseline)


if __name__ == "__main__":
    main()
