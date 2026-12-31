#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual install functions and first-login script without a live desktop."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    share = root / "usr/share/juniper"
    grid = repo / "rootfs/usr/share/juniper/logo.txt"
    photos = root / "usr/share/backgrounds/juniper"
    for package in ("juniper-wallpapers", "juniper-branding", "juniper-desktop-xfce"):
        recipe = repo / "packages/base" / package
        files = root / package
        shutil.copytree(recipe / "files", files)
        for src in (grid, repo / "rootfs/etc/hostname", repo / "LICENSES/CC-BY-4.0.txt",
                    repo / "LICENSES/GPL-3.0-or-later.txt"):
            shutil.copy(src, files)
        subprocess.run(["bash", "-ec", 'source "$1"; do_install', "test", recipe / "template"],
                       env=dict(os.environ, FILESDIR=str(files), DESTDIR=tmp), check=True)
        if package == "juniper-wallpapers":
            allowed = {f"share/backgrounds/juniper/{name}.jpg" for name in
                       ("juniper", "meadows", "mountain", "old-growth", "winter")}
            allowed |= {"share/licenses/juniper-wallpapers/" + name for name in
                        ("ARTWORK-NOTICE", "CC-BY-4.0.txt")}
            contents = [p for p in (root / "usr").rglob("*") if p.is_file()]
            assert {str(p.relative_to(root / "usr")) for p in contents} == allowed
            assert all(p.stat().st_mode & 0o777 == 0o644 and not p.is_symlink() for p in contents)
            assert not list((repo / "packages/base/juniper-desktop-xfce/files").glob("*.jpg"))
            # A changed JPEG must fail before staging any payload, even with its old name.
            with (files / "juniper.jpg").open("ab") as out:
                out.write(b"changed")
            empty = root / "negative"
            result = subprocess.run(["bash", "-ec", 'source "$1"; do_install', "test", recipe / "template"],
                                    env=dict(os.environ, FILESDIR=str(files), DESTDIR=str(empty)))
            assert result.returncode and not empty.exists()

    def relocate(path):
        path.write_text(path.read_text().replace("/usr/share/", tmp + "/usr/share/"))

    fetch = root / "usr/bin/juniper-fetch"
    relocate(fetch)
    shutil.copy(grid, share / "logo.txt")
    registry = share / "logo-v1.tsv"
    with registry.open("a") as out:
        out.write("future\tcompact\nunsafe\t../../etc/passwd\n")
    compact = subprocess.check_output([fetch, "logo", "future"])
    assert compact == (share / "logo-small.txt").read_bytes()
    assert compact.count(b"o") >= 2 and b"\x1b" not in compact
    for key in ("unsafe", "unknown"):
        assert subprocess.run([fetch, "logo", key]).returncode == 2
    for key, a, b in (("fastfetch-small", b"$1", b"$2"), ("neofetch", b"${c1}", b"${c2}")):
        data = subprocess.check_output([fetch, "logo", key])
        assert b + b"o" + a in data and data.replace(a, b"").replace(b, b"") == compact

    # Screenfetch 3.9.1 shuffles in its ASCII branch. Require the native
    # text path on every default invocation, without retrying a bad run.
    screen = root / "screenfetch"
    screen.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "${STATUS:-0}"\n')
    screen.chmod(0o755)
    env = dict(os.environ, HOME=tmp, PATH=tmp + os.pathsep + os.environ["PATH"], STATUS="0")
    command = [fetch, "screenfetch"]
    hook = share / "screenfetch-logo.sh"
    assert subprocess.check_output(command, env=env, text=True).splitlines() == ["-n", "-a", str(hook)]
    relocate(hook)
    assert subprocess.check_output(["bash", hook], env=env) == compact
    assert subprocess.run(command, env=dict(env, STATUS="42"), capture_output=True).returncode == 42
    assert subprocess.check_output(command + ["-a", "mine"], env=env) == b"-a\nmine\n"
    (root / ".screenfetchOR").touch()
    assert subprocess.check_output(command, env=env) == b"\n"

    notice = (root / "usr/share/licenses/juniper-wallpapers/ARTWORK-NOTICE").read_text()
    assert hashlib.sha256(notice.encode()).hexdigest() == "d76a14420cccde20a82cd9667ab1ecf7415d6f8242e8f4921bdf65bc43f776f2"
    pins = dict(re.findall(r"^(\S+\.jpg) .+\nhttps://.+\nhttps://.+\n\d+x\d+ SHA256 ([a-f0-9]{64})$", notice, re.M))
    assert set(pins) == {p.name for p in photos.glob("*.jpg")}
    assert len(list(photos.glob("*.jpg"))) == 5
    for photo in photos.glob("*.jpg"):
        data = photo.read_bytes()
        assert data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
        assert hashlib.sha256(data).hexdigest() == pins[photo.name]

    session = root / "usr/libexec/juniper-xfce"
    relocate(session)
    for name, body in {"startxfce4": ":", "dbus-update-activation-environment": ":",
                       "xrandr": "printf 'A connected\\nB connected\\nC disconnected\\n'",
                       "xfconf-query": 'if [ "$3" = -l ]; then echo "$EXISTING"; exit "$QUERY"; else echo "$@"; fi'}.items():
        command = root / name
        command.write_text("#!/bin/sh\n" + body + "\n")
        command.chmod(0o755)

    def run(existing="", status="0"):
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], XDG_CONFIG_HOME=tmp,
                   EXISTING=existing, QUERY=status, DBUS_SESSION_BUS_ADDRESS="fixture")
        return subprocess.check_output([session], env=env, text=True)

    fresh = run()
    assert fresh.count("/juniper.jpg") == fresh.count("image-style -n -t int -s 4") == 2
    assert "monitorC" not in fresh and "single-workspace-mode" in fresh
    assert not run("/backdrop/single-workspace-mode")
    assert not run("/backdrop/screen0/monitorA/workspace0/last-image")
    assert not run(status="1")
    (photos / "juniper.jpg").unlink()
    assert run().count("/ridgeline.svg") == 2
    xml = root / "xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
    xml.parent.mkdir(parents=True)
    xml.write_bytes(b"personal desktop settings")
    assert not run()
    assert xml.read_bytes() == b"personal desktop settings"
    xml.unlink()
    xml.symlink_to("missing-per-user-config")
    assert not run()
