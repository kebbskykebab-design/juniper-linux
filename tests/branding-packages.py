#!/usr/bin/env python3
"""Check strict package ownership, the offline closure and preservation of upstream boot packages."""
import argparse
import os
from collections import defaultdict
from pathlib import Path
import plistlib
import subprocess
import tempfile
import tarfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cache", type=Path)
parser.add_argument("snapshot", type=Path)
args = parser.parse_args()
project = Path(__file__).resolve().parents[1]
cache = args.cache.resolve() / "packages"
snapshot = args.snapshot.resolve()


def member(pkg, name):
    return subprocess.check_output(["bsdtar", "-xOqf", pkg, "./" + name])


def dictionary(pkg, name):
    return plistlib.loads(member(pkg, name + ".plist"))


def attributes(pkg):
    with subprocess.Popen(["bsdtar", "-cf", "-", "@" + str(pkg)], stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            result = {m.name: (m.type, m.mode, m.uid, m.gid, m.linkname) for m in tar}
        assert proc.wait() == 0
    return result


def payload(pkg):
    paths = {}
    for kind, items in dictionary(pkg, "files").items():
        if kind == "dirs":
            continue
        for item in items:
            # The pinned builder normalizes timestamps to the release epoch.
            paths[item["file"]] = (kind, {k: v for k, v in item.items() if k != "mtime"})
    return paths


patched = {
    "runit-void": {"/etc/runit/1", "/etc/hostname", "/etc/locale.conf", "/etc/rc.conf",
                   "/etc/rc.local", "/etc/rc.shutdown"},
    "grub": {"/etc/default/grub"},
    "efibootmgr": {"/etc/kernel.d/post-install/50-efibootmgr", "/etc/kernel.d/post-remove/50-efibootmgr"},
}
archives = {}
for manifest in ["x86_64.sha256", "xfce-x86_64.sha256"]:
    for line in (project / "bootstrap" / manifest).read_text().splitlines():
        pkg = cache / line.split()[1]
        name = dictionary(pkg, "props")["pkgname"]
        archives[name] = pkg

for name, changes in patched.items():
    upstream = archives[name]
    new, = snapshot.glob(name + "-[0-9]*.xbps")
    old_attrs, new_attrs = attributes(upstream), attributes(new)
    # efibootmgr gains a pre-upgrade script to protect locally edited hooks.
    if name == "efibootmgr":
        assert new_attrs.pop("./INSTALL")[1] == 0o755
    assert old_attrs == new_attrs, name
    before, after = payload(upstream), payload(new)
    assert before.keys() == after.keys(), name
    assert {f for f in before if before[f] != after[f]} == changes, name
    for key, value in dictionary(upstream, "props").items():
        if key in {"architecture", "license", "run_depends", "provides", "shlib-requires",
                   "alternatives", "homepage", "install-msg", "changelog"}:
            assert dictionary(new, "props")[key] == value, (name, key)
    if name in ("runit-void", "grub"):
        for action in ("INSTALL", "REMOVE"):
            old_script, script = member(upstream, action), member(new, action)
            if name == "runit-void" and action == "INSTALL":
                assert script.endswith(old_script.split(b"\n", 1)[1])
            else:
                assert old_script == script, (name, action)

del archives["base-files"]
for pkg in sorted(snapshot.glob("*.xbps")):
    archives[dictionary(pkg, "props")["pkgname"]] = pkg
owners = defaultdict(list)
for name, pkg in archives.items():
    for path in payload(pkg):
        owners[path].append(name)
for path, names in owners.items():
    if any(name.startswith("juniper-") or name in patched for name in names):
        assert len(names) == 1, (path, names)
for path, owner in {"/etc/os-release": "juniper-base-files", "/usr/lib/os-release": "juniper-base-files",
                    "/etc/issue": "juniper-base-files", "/usr/share/juniper/logo.txt": "juniper-release",
                    "/usr/bin/juniper-motd": "juniper-branding", "/etc/profile.d/juniper-motd.sh": "juniper-branding",
                    "/etc/xdg/fastfetch/config.jsonc": "juniper-branding",
                    "/usr/share/juniper/logo-small.txt": "juniper-branding", "/usr/bin/juniper-fetch": "juniper-branding",
                    "/usr/bin/juniper-migrate-hostname": "juniper-branding",
                    "/usr/share/juniper/default-hostname": "juniper-branding",
                    "/usr/share/juniper/hyfetch.json": "juniper-branding",
                    "/usr/bin/pfetch": "juniper-pfetch", "/usr/bin/juniper-pfetch": "juniper-pfetch",
                    "/usr/libexec/juniper/pfetch": "juniper-pfetch",
                    "/usr/share/man/man1/pfetch.1": "juniper-pfetch",
                    "/etc/runit/1": "runit-void", "/etc/hostname": "runit-void", "/etc/default/grub": "grub",
                    "/usr/share/backgrounds/juniper/mountain.jpg": "juniper-wallpapers",
                    "/usr/share/backgrounds/juniper/old-growth.jpg": "juniper-wallpapers",
                    "/usr/share/backgrounds/juniper/winter.jpg": "juniper-wallpapers",
                    "/usr/share/backgrounds/juniper/meadows.jpg": "juniper-wallpapers",
                    "/usr/share/backgrounds/juniper/juniper.jpg": "juniper-wallpapers",
                    "/usr/share/licenses/juniper-wallpapers/ARTWORK-NOTICE": "juniper-wallpapers",
                    "/usr/share/licenses/juniper-wallpapers/CC-BY-4.0.txt": "juniper-wallpapers",
                    "/usr/share/backgrounds/juniper/ridgeline.svg": "juniper-desktop-xfce"}.items():
    assert owners[path] == [owner], (path, owners[path])
assert "juniper-branding" not in owners.get("/etc/motd", [])
wallpapers = archives["juniper-wallpapers"]
props = dictionary(wallpapers, "props")
assert props["architecture"] == "noarch" and props["license"] == "CC-BY-4.0" and not props.get("run_depends")
assert len(payload(wallpapers)) == 7
assert "pfetch>=0" in dictionary(archives["juniper-pfetch"], "props")["conflicts"]
for jpg in (project / "packages/base/juniper-wallpapers/files").glob("*.jpg"):
    assert member(wallpapers, f"usr/share/backgrounds/juniper/{jpg.name}") == jpg.read_bytes()

full = member(archives["juniper-release"], "usr/share/juniper/logo.txt")
expected = subprocess.check_output(["awk", "-f",
    project / "packages/base/juniper-branding/files/small-logo.awk"], input=full)
small = member(archives["juniper-branding"], "usr/share/juniper/logo-small.txt")
assert small == expected and len(small.splitlines()) < len(full.splitlines())
assert max(map(len, small.splitlines())) < max(map(len, full.splitlines()))
assert member(archives["juniper-branding"], "usr/share/juniper/default-hostname") == (project / "rootfs/etc/hostname").read_bytes()
for name, paths in {
    "juniper-branding": {"usr/bin/juniper-fetch": 0o755, "usr/share/juniper/logo-small.txt": 0o644,
                         "usr/bin/juniper-motd": 0o755, "etc/profile.d/juniper-motd.sh": 0o644,
                         "usr/bin/juniper-migrate-hostname": 0o755, "usr/share/juniper/default-hostname": 0o644},
    "juniper-pfetch": {"usr/bin/juniper-pfetch": 0o755, "usr/bin/pfetch": 0o755},
}.items():
    attrs = attributes(archives[name])
    for path, mode in paths.items():
        assert attrs["./" + path][1] == mode, path

with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp) / "repo"
    repo.mkdir()
    for archive in archives.values():
        (repo / archive.name).symlink_to(archive)
    subprocess.run(["xbps-rindex", "-a", *repo.glob("*.xbps")], stdout=subprocess.DEVNULL, check=True)
    root = Path(tmp) / "root"
    root.mkdir()
    roots = (project / "bootstrap/roots").read_text().split()
    for extra in ([], ["juniper-desktop-xfce"]):
        plan = subprocess.check_output(["xbps-install", "-r", root, "-i", "-R", repo, "-n",
                                        "juniper-base-files", "juniper-release", *roots, *extra], text=True)
        packages = {line.split()[0].rsplit("-", 1)[0] for line in plan.splitlines()}
        assert {"juniper-wallpapers", "juniper-pfetch"} <= packages
        assert ("juniper-desktop-xfce" in packages) == bool(extra)
        if not extra:
            assert not {"xfce4", "xfdesktop", "lightdm", "xorg-server"} & packages
    env = {**os.environ, "XBPS_TARGET_ARCH": "x86_64"}
    subprocess.run(["xbps-install", "-r", root, "-i", "-R", repo, "-y", "juniper-pfetch"],
                   stdout=subprocess.DEVNULL, check=True, env=env)
    personal = root / "root/.config/fastfetch/config.jsonc"
    personal.parent.mkdir(parents=True, exist_ok=True)
    personal.write_text('{"logo": {"type": "none"}}\n')
    subprocess.run(["xbps-remove", "-r", root, "-y", "juniper-pfetch", "juniper-branding"],
                   stdout=subprocess.DEVNULL, check=True, env=env)
    assert not (root / "usr/bin/juniper-pfetch").exists()
    assert not (root / "usr/bin/pfetch").exists()
    assert not (root / "usr/libexec/juniper/pfetch").is_symlink()
    assert not (root / "usr/share/juniper/logo-small.txt").exists()
    assert (root / "usr/share/juniper/logo.txt").read_bytes() == full
    assert personal.read_text() == '{"logo": {"type": "none"}}\n'
    # Change files that stock Void did and did not designate as configuration.
    stock = Path(tmp) / "stock"
    stock.mkdir()
    for line in (project / "bootstrap/x86_64.sha256").read_text().splitlines():
        pkg = cache / line.split()[1]
        (stock / pkg.name).symlink_to(pkg)
    subprocess.run(["xbps-rindex", "-a", *stock.glob("*.xbps")], stdout=subprocess.DEVNULL, check=True)
    install = ["xbps-install", "-r", root, "-i", "-Uy"]
    subprocess.run([*install, "-R", stock, "runit-void", "grub", "efibootmgr"],
                   stdout=subprocess.DEVNULL, check=True, env=env)
    assert (root / "etc/hostname").read_text() == "void-live\n"
    custom = {}
    for rel in ("etc/runit/1", "etc/default/grub", "etc/kernel.d/post-remove/50-efibootmgr"):
        path = root / rel
        custom[path] = path.read_bytes() + b"\n# administrator customization\n"
        path.write_bytes(custom[path])
    # Cross-architecture unpack bypasses all maintainer scripts. Execute the
    # native pre-upgrade guards against the same target DB, then exercise XBPS's
    # documented preserve mechanism for scriptless migration.
    for name in ("runit-void", "efibootmgr"):
        guard = Path(tmp) / (name + "-INSTALL")
        guard.write_bytes(member(archives[name], "INSTALL"))
        result = subprocess.run(["sh", guard, "pre", name, "new", "yes"], cwd=root, capture_output=True)
        assert result.returncode and b"Upgrade stopped" in result.stderr, result
    config = root / "etc/xbps.d"
    config.mkdir(exist_ok=True)
    (config / "95-keep-local.conf").write_text("".join(
        f"preserve=/{path.relative_to(root)}\n" for path in custom))
    subprocess.run([*install, "-R", snapshot, "-R", stock, "grub", "runit-void", "efibootmgr"],
                   stdout=subprocess.DEVNULL, check=True, env=env)
    for path, content in custom.items():
        assert path.read_bytes() == content, path
    assert (root / "etc/hostname").read_text() == "juniper\n"
print("Passed boot package payload and metadata checks, unique ownership, CLI and XFCE offline transactions.")
