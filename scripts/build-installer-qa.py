# Copyright (C) kebbskykebab-design
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the local 0.4 QA installer from frozen packages in an offline namespace."""
import argparse
import csv
import os
from pathlib import Path
import plistlib
import shutil
import subprocess as sp

import candidate_inputs as candidate
from candidate_inputs import PROJECT, pinned, require

SCRIPTS = PROJECT / "scripts"
INDEX = "x86_64-repodata"
EFI = "0e413aa6d0f54bc0dc5ad93344dc0b254603803c6a0ac02e5dc2710ee71b7f66"
BOOT_MANIFEST = "a673ad92a9ade5a0786fb4fd14e4aa890c1ee90ef22c7c3bc74fd931bb94175f"
REFRESH_INDEX = "ea986171f82cf59e28566adf875152862295acb96b3ae968bc1c4292d6478e07"
REFRESH_SEED = "6db0f8f759ea0f99c27e25e0ba40242f4fdf262b07bc8bd30e225a3d3356c52f"
REFRESH_BOOT = "165f41fb57fb978e5d651e4744e6ee32c509a562593c60dede1a68dffe2697d6"
MAINTENANCE_INDEX = "66b8fb5d15b79d1b9d4608a1882f5f20c8026b6113775b61f4108709208111e8"
MAINTENANCE_SEED = "9cadd591bd4439f27680c5f667c77f4344b338ce4df9571ff89cd6a3cab3059a"
MAINTENANCE_BOOT = "d642e77bd22bfd712de0b569916d200d3b9324d066795a33421157ad78969e41"
COMPONENTS_INDEX = "b10a3de3e879831f0a92167efa213fa800c1fb0f9141b33c7f9d6a91cc820e97"
COMPONENTS_SEED = "9d95d7252e369f6a84002612ddb28093ccff14d60404dd60fca2e12391176221"
KERNEL = "6.12.120_1"
EPOCH = "1796428800"


def member(path, name):
    return sp.check_output(["bsdtar", "-xOqf", path, name])


def snapshot_index(snapshot, public):
    # The earlier nine-package QA transaction provides the public XBPS metadata.
    # Its signed checksums cover this input index, not the new installer.
    signed = pinned(snapshot / "SHA256SUMS", "d5e4a51e747ccff9f16e01d5c98b00aa1beb54d933c546031f3932ec7ea9f409")
    signature = pinned(snapshot / "SHA256SUMS.sig", "8749e4aee2741880c3ecd83b830059a51a0f1af9a2306d73adbc08e458d8db0b")
    sp.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", signature, signed], check=True)
    records = {name: digest for digest, name in (line.split("  ", 1) for line in signed.read_text().splitlines())}
    return pinned(snapshot / "repo" / INDEX, records["./repo/" + INDEX])


def refresh_index(snapshot, public, *, maintenance=False, components=False):
    require(not (maintenance and components), "choose one QA index")
    if components:
        checksum = "d4a801f2f4a7d38f28db6ab62c29ba27bd49ae3986d69ecdce594faeb0c6fcc4"
        signature = "23c0a33bfeb0b8fad22470fc38493e248f4cbedfc252f1d8d5adfa0b867539e2"
        expected = COMPONENTS_INDEX
    elif maintenance:
        checksum = "2b380a138a0d1627e8b550a91a3c7b9b568c903f730e47a351355b421322bf6e"
        signature = "cce47d98e11d18d42af255a8d4cfcde2da12db0ce83ce9fb81672a4a6acaaff0"
        expected = MAINTENANCE_INDEX
    else:
        checksum = "797d85309b1d5799ad720e40a7353f17d007f36edd1c87582c0d9f3ba2ee1fe6"
        signature = "5e62005d9d06822492ccc94525fdb67c831698295243660d7a91c2e4e69e5b02"
        expected = REFRESH_INDEX
    manifest = pinned(snapshot / "SHA256SUMS", checksum)
    sig = pinned(snapshot / "SHA256SUMS.sig", signature)
    sp.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", sig, manifest], check=True)
    require(manifest.read_text() == expected + "  ./repo/" + INDEX + "\n", "refresh manifest")
    return pinned(snapshot / "repo" / INDEX, expected)


def prepare_payload(inputs, snapshot, work, rows, *, refresh=False, maintenance=False, components=False):
    plans = candidate.stage(inputs, work, rows)
    repo = work / "juniper"
    (work / "keys").mkdir()
    key, key_sha, _ = candidate.qa_key(refresh=refresh, maintenance=maintenance, components=components)
    trust = work / "keys" / key
    shutil.copyfile(inputs / key, trust)
    pinned(trust, key_sha)
    if refresh or maintenance or components:
        seed_index = refresh_index(snapshot, work / "qa.pem", maintenance=maintenance, components=components)
    else:
        seed_index = snapshot_index(snapshot, work / "qa.pem")
    index = repo / INDEX
    expected = member(index, "index.plist")
    shutil.copyfile(seed_index, index)
    if components:
        pinned(index, COMPONENTS_INDEX)
        pinned(work / "seed" / INDEX, COMPONENTS_SEED)
    elif refresh or maintenance:
        pinned(index, MAINTENANCE_INDEX if maintenance else REFRESH_INDEX)
        pinned(work / "seed" / INDEX, MAINTENANCE_SEED if maintenance else REFRESH_SEED)
    else:
        pinned(index, "6cbbd9a6c99623107e03c10e9a8a698e5ef563d2187073fce9d365b7255e7a1b")
        require(member(index, "index-meta.plist") == trust.read_bytes(), "snapshot signer")
        sp.run([work / "tools/usr/bin/xbps-rindex", "-a", *sorted(repo.glob("*.xbps"))], check=True)
        pinned(index, "7868f49bdbc0c0c62b70476d55742824b8c4f91652a89eeb296da32aaa4d6289")
        pinned(work / "seed" / INDEX, "e8a7efa4270b43a38bb2bb819ccd2ec58f0681302605d2c14582f20b31d4fd69")
    require(member(index, "index.plist") == expected and
            member(index, "index-meta.plist") == trust.read_bytes(), "QA repository metadata")
    # Keep the original media modes independent of input and caller umasks.
    repo.chmod(0o755)
    for row in rows:
        if row["signer"] == "qa":
            sig = row["archive"] + ".sig2"
            shutil.copyfile(inputs / "packages" / sig, repo / sig)
            pinned(repo / sig, row["sig2_sha256"])
    for filename in ("etc/os-release", "etc/hostname", "usr/share/juniper/logo.txt"):
        shutil.copyfile(PROJECT / "rootfs" / filename, work / Path(filename).name)
    for archive, filename, local in (
        ("juniper-base-files-0.146_5.x86_64.xbps", "./usr/lib/os-release", work / "os-release"),
        ("juniper-release-0.4_1.noarch.xbps", "./usr/share/juniper/version", PROJECT / "rootfs/usr/share/juniper/version"),
    ):
        require(member(repo / archive, filename) == local.read_bytes(), archive)
    candidate.verify_plans(work, plans, maintenance=maintenance or components)


def live_inventory(root, rows):
    # The live recipe leaves the live database in the unpacked state.
    db = plistlib.loads((root / "var/db/xbps/pkgdb-0.38.plist").read_bytes())
    require(isinstance(db.pop("_XBPS_ALTERNATIVES_", None), dict), "live XBPS alternatives")
    expected = {r["archive"]: r["sha256"] for r in rows}
    actual = {v["pkgver"] + "." + v["architecture"] + ".xbps": v["filename-sha256"]
              for v in db.values() if v["state"] == "unpacked"}
    require(len(db) == len(expected) == 71 and actual == expected, "live XBPS versions, hashes or states")


def verify_terminfo(root, initrd):
    # The dracut 112 terminfo module can continue after a failed copy.
    for name in ("l/linux", "v/vt100", "v/vt102", "v/vt220"):
        path = "usr/share/terminfo/" + name
        source = root / path
        require(source.is_file() and not source.is_symlink() and source.stat().st_size > 0 and
                member(initrd, path) == source.read_bytes(), path)


def live_boot(work, boot, rows, *, refresh=False):
    kernel = "6.12.123_1" if refresh else KERNEL
    root = boot.parent / "rootfs"
    live = candidate.live_rows(rows, refresh=refresh)
    with (boot.parent / "live-inputs.tsv").open("x") as stream:
        writer = csv.DictWriter(stream, ("archive", "sha256", "sig2_sha256", "signer"),
                                delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(live)
    static = pinned(work / "tools/usr/bin/xbps-install.static",
                    "f7add42d8cef68ddbf475ad1bba95aa1442d9715433b2d9300f611ec2f69bd68")
    # Stay in the caller's verified offline namespace. A second network namespace
    # would make bwrap try to bring up lo via netlink on restricted runners.
    candidate.offline()
    sandbox = ["bwrap", "--unshare-all", "--share-net", "--uid", "0", "--gid", "0", "--clearenv",
               "--setenv", "LC_ALL", "C"]
    timed = [*sandbox, "--setenv", "SOURCE_DATE_EPOCH", EPOCH]
    usr = ["--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib"]
    devices = ["--dev", "/dev", "--proc", "/proc"]

    def unpack(*names):
        sp.run([*timed, "--cap-add", "CAP_SYS_CHROOT", "--setenv", "XBPS_ARCH", "x86_64",
                "--setenv", "PATH", "/usr/bin", "--ro-bind", "/usr", "/usr",
                *usr, "--symlink", "usr/lib64", "/lib64", "--ro-bind", static, "/xbps-install",
                "--ro-bind", work / "live", "/packages", "--bind", root, "/target",
                *devices, "--tmpfs", "/tmp", "--", "/xbps-install", "-r", "/target", "-i",
                "-R", "/packages", "--reproducible", "-Uy", *names], check=True)

    # Keep the three transactions separate and supply terminfo before dracut.
    old_mask = os.umask(0o022)
    try:
        root.mkdir()
        unpack(*candidate.LIVE_CORE)
        unpack("runit-void")
        unpack("ncurses-base")
        etc = root / "etc"
        (etc / "xbps.d").mkdir(exist_ok=True)
        (etc / "xbps.d/00-repository-main.conf").write_text(
            "# The Juniper live installer uses its bundled offline package repositories.\n")
        (etc / "hosts").write_text("127.0.0.1 localhost\n")
        (etc / "hostname").write_text("juniper-installer\n")
        shutil.copyfile(root / "boot" / ("vmlinuz-" + kernel), boot / "vmlinuz")
        sp.run([*timed, "--bind", root, "/", *devices, "--dir", "/sys",
                "--setenv", "PATH", "/usr/bin:/usr/sbin:/bin:/sbin", "--setenv", "HOME", "/root",
                "--setenv", "TZ", "UTC", "--", "/usr/bin/dracut", "--force", "--reproducible",
                "--gzip", "--no-hostonly", "--no-early-microcode", "--force-add", "dmsquash-live",
                "--omit", "systemd systemd-initrd network network-legacy network-manager",
                "--add-drivers", "virtio_pci virtio_blk ahci sd_mod sr_mod xhci_pci usb_storage uas loop squashfs overlay iso9660",
                "--install", "/usr/bin/install", "/boot/juniper-live.initrd", kernel], check=True)
        (root / "boot/juniper-live.initrd").rename(boot / "initrd")
        verify_terminfo(root, boot / "initrd")
    finally:
        os.umask(old_mask)
    live_inventory(root, live)
    # mksquashfs requires the explicit timestamps without SOURCE_DATE_EPOCH.
    sp.run([*sandbox, "--ro-bind", root, "/tree", "--ro-bind", root / "usr", "/usr",
            *usr, "--symlink", "usr/lib", "/lib64", "--bind", boot, "/out", *devices,
            "--tmpfs", "/tmp", "--setenv", "PATH", "/usr/bin", "--", "/usr/bin/mksquashfs",
            "/tree", "/out/squashfs.img", "-noappend", "-all-root", "-comp", "zstd", "-processors", "4",
            "-no-progress", "-all-time", EPOCH, "-mkfs-time", EPOCH], check=True)
    with (boot / "SHA256SUMS").open("x") as stream:
        sp.run(["sha256sum", "efiboot.img", "initrd", "squashfs.img", "vmlinuz"], cwd=boot, stdout=stream, check=True)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "qa_snapshot", "efi_image", "output"):
        parser.add_argument(name, type=Path)
    fixtures = parser.add_mutually_exclusive_group()
    fixtures.add_argument("--refresh", action="store_true", help="use the first security refresh fixture")
    fixtures.add_argument("--components", action="store_true", help="use the 450-package components fixture")
    fixtures.add_argument("--maintenance", action="store_true", help="use the 450-package maintenance fixture")
    args = parser.parse_args()
    candidate.offline()
    os.umask(0o077)
    inputs = args.inputs.resolve(strict=True)
    efi = pinned(args.efi_image, EFI)
    args.output.mkdir()
    out = args.output.resolve()
    work, boot = out / "stage", out / "boot"
    work.mkdir()
    boot.mkdir()
    shutil.copyfile(efi, boot / "efiboot.img")
    pinned(boot / "efiboot.img", EFI)
    print("0.4 local QA lock", candidate.LOCK_SHA, flush=True)
    manifest = REFRESH_BOOT if args.refresh else BOOT_MANIFEST
    if args.refresh:
        print("QA refresh delta", candidate.REFRESH_SHA, flush=True)
    if args.maintenance:
        manifest = MAINTENANCE_BOOT
        print("QA maintenance delta", candidate.MAINTENANCE_SHA, flush=True)
    if args.components:
        manifest = MAINTENANCE_BOOT  # The 71 live archives are unchanged.
        print("QA components delta", candidate.COMPONENTS_SHA, flush=True)
    options = dict(refresh=args.refresh, maintenance=args.maintenance, components=args.components)
    rows = candidate.verify(inputs, work, **options)
    prepare_payload(inputs, args.qa_snapshot, work, rows, **options)
    live_boot(work, boot, rows, refresh=args.refresh or args.maintenance or args.components)
    pinned(boot / "SHA256SUMS", manifest)
    iso = out / "juniper-install.iso"
    sp.run([SCRIPTS / "build-installer-media", "--live-inputs-qa-04", boot, manifest, work, iso],
           env={**os.environ, "SOURCE_DATE_EPOCH": "1738454400"}, check=True)
    sp.run([SCRIPTS / "build-installer-usb", iso, out / "usb"], check=True)
    images = [iso.name, "usb/juniper-install-usb.img"]
    with (out / "SHA256SUMS").open("x") as stream:
        sp.run(["sha256sum", *images], cwd=out, check=True, stdout=stream)
    print((out / "SHA256SUMS").read_text(), end="")


if __name__ == "__main__":
    main()
