#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the actual install functions and first-login script without a live desktop."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    share = root / "usr/share/juniper"
    grid = repo / "rootfs/usr/share/juniper/logo.txt"
    for package in ("juniper-branding", "juniper-desktop-xfce"):
        recipe = repo / "packages/base" / package
        files = root / package
        shutil.copytree(recipe / "files", files)
        for src in (grid, repo / "rootfs/etc/hostname", repo / "LICENSES/CC-BY-4.0.txt",
                    repo / "LICENSES/GPL-3.0-or-later.txt"):
            shutil.copy(src, files)
        subprocess.run(["bash", "-ec", 'source "$1"; do_install', "test", recipe / "template"],
                       env=dict(os.environ, FILESDIR=str(files), DESTDIR=tmp), check=True)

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

    photos = root / "usr/share/backgrounds/juniper"
    notice = (root / "usr/share/licenses/juniper-desktop-xfce/ARTWORK-NOTICE").read_text()
    assert len(list(photos.glob("*.jpg"))) == 5
    for photo in photos.glob("*.jpg"):
        data = photo.read_bytes()
        assert data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
        assert hashlib.sha256(data).hexdigest() in notice and photo.name in notice

    session = root / "usr/libexec/juniper-xfce"
    relocate(session)
    for name, body in {"startxfce4": ":", "dbus-update-activation-environment": ":",
                       "xrandr": "printf 'A connected\\nB connected\\nC disconnected\\n'",
                       "xfconf-query": 'if [ "$3" = -l ]; then echo "$EXISTING"; else echo "$@"; fi'}.items():
        command = root / name
        command.write_text("#!/bin/sh\n" + body + "\n")
        command.chmod(0o755)

    def run(existing=""):
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], XDG_CONFIG_HOME=tmp,
                   EXISTING=existing, DBUS_SESSION_BUS_ADDRESS="fixture")
        return subprocess.check_output([session], env=env, text=True)

    fresh = run()
    assert fresh.count("/juniper.jpg") == fresh.count("image-style -n -t int -s 4") == 2
    assert "monitorC" not in fresh and "single-workspace-mode" in fresh
    assert not run("/backdrop/single-workspace-mode")
    (photos / "juniper.jpg").unlink()
    assert run().count("/ridgeline.svg") == 2
    xml = root / "xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
    xml.parent.mkdir(parents=True)
    xml.touch()
    assert not run()
