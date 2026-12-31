#!/usr/bin/env bash
# Stage only Juniper-owned packages inside the user's Void checkout.
set -euo pipefail
update=false
if [[ ${1:-} == --update ]]; then update=true; shift; fi
if (( $# > 1 )); then
    echo "Usage: $0 [--update] [void-packages-directory]" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/.." && pwd -P)
read -r revision < "$repo/bootstrap/void-packages.commit"
tree=$(realpath -m -- "${1:-"$repo/.juniper-build/void-packages-$revision"}")
srcpkgs="$tree/srcpkgs"
base="$repo/packages/base/juniper-base-files"
release="$repo/packages/base/juniper-release"
fail() { echo "sync-packages: $*" >&2; exit 1; }

[[ $tree != "$(realpath -m -- "$repo/void-packages")" ]] ||
    fail "Legacy checkout reserved at $tree. Use scripts/setup-void-build for a managed worktree."
[[ -f $tree/xbps-src && -d $srcpkgs && ! -L $srcpkgs ]] ||
    fail "Expected xbps-src and srcpkgs/ in $tree. Run scripts/setup-void-build first."
sources=() paths=() modes=()
add_file() {
    sources+=("$1")
    paths+=("$2")
    modes+=("$3")
}
for pkg in juniper-branding juniper-desktop-xfce juniper-pfetch juniper-wallpapers; do
    add_file "$repo/packages/base/$pkg/template" "$pkg/template" 644
done
for file in motd.sh fastfetch.jsonc hyfetch.json prompt.sh small-logo.awk render.awk logo-v1.tsv screenfetch-logo.sh; do
    add_file "$repo/packages/base/juniper-branding/files/$file" "juniper-branding/files/$file" 644
done
add_file "$repo/packages/base/juniper-branding/files/juniper-fetch" juniper-branding/files/juniper-fetch 755
add_file "$repo/packages/base/juniper-branding/files/juniper-motd" juniper-branding/files/juniper-motd 755
add_file "$repo/packages/base/juniper-branding/files/juniper-migrate-hostname" juniper-branding/files/juniper-migrate-hostname 755
add_file "$repo/rootfs/etc/hostname" juniper-branding/files/hostname 644
add_file "$repo/packages/base/juniper-pfetch/files/juniper-pfetch" juniper-pfetch/files/juniper-pfetch 755
add_file "$repo/packages/base/juniper-pfetch/UPSTREAM-LICENSE" juniper-pfetch/files/UPSTREAM-LICENSE 644
add_file "$repo/packages/base/juniper-pfetch/patches/juniper-default.patch" juniper-pfetch/patches/juniper-default.patch 644
add_file "$repo/LICENSES/GPL-3.0-or-later.txt" juniper-pfetch/files/GPL-3.0-or-later.txt 644
add_file "$repo/rootfs/usr/share/juniper/logo.txt" juniper-branding/files/logo.txt 644
for file in mountain.jpg old-growth.jpg winter.jpg meadows.jpg juniper.jpg; do
    add_file "$repo/packages/base/juniper-wallpapers/files/$file" "juniper-wallpapers/files/$file" 644
done
for file in ridgeline.svg session.desktop session.sh seat.conf greeter.conf gtk.css panel.xml wallpaper.desktop xsettings.xml; do
    add_file "$repo/packages/base/juniper-desktop-xfce/files/$file" "juniper-desktop-xfce/files/$file" 644
done
add_file "$repo/rootfs/usr/share/juniper/logo.txt" juniper-desktop-xfce/files/logo.txt 644
add_file "$repo/packages/base/juniper-boot-defaults/build" juniper-boot-defaults/build 755
add_file "$repo/rootfs/etc/hostname" juniper-boot-defaults/hostname 644
add_file "$release/template" juniper-release/template 644
add_file "$repo/rootfs/usr/share/juniper/version" juniper-release/files/version 644
add_file "$repo/rootfs/usr/share/juniper/logo.txt" juniper-release/files/logo.txt 644
# Stage canonical license texts and package-specific attribution for Juniper artwork.
for pkg in juniper-release juniper-branding juniper-desktop-xfce juniper-wallpapers; do
    add_file "$repo/LICENSES/CC-BY-4.0.txt" "$pkg/files/CC-BY-4.0.txt" 644
    add_file "$repo/packages/base/$pkg/files/ARTWORK-NOTICE" "$pkg/files/ARTWORK-NOTICE" 644
    if [[ $pkg != juniper-release && $pkg != juniper-wallpapers ]]; then
        add_file "$repo/LICENSES/GPL-3.0-or-later.txt" "$pkg/files/GPL-3.0-or-later.txt" 644
    fi
done
add_file "$repo/rootfs/etc/os-release" juniper-base-files/os-release 644
add_file "$base/build" juniper-base-files/build 755
add_file "$base/INSTALL" juniper-base-files/INSTALL 644
add_file "$base/manifest" juniper-base-files/manifest 644

[[ -f $base/manifest && -r $base/manifest && -s $base/manifest ]] || fail "Missing, unreadable or empty manifest: $base/manifest"
declare -A listed=()
while read -r mode path || [[ -n $mode || -n $path ]]; do
    [[ $mode =~ ^[0-7]{3,4}$ ]] || fail "Invalid octal mode in manifest: '$mode' for '$path'"
    case "/$path/" in
        *//*|*/../*|*/./*|*[[:cntrl:]]*) fail "Invalid relative path in manifest: '$path'" ;;
    esac
    [[ ! ${listed[$path]+seen} ]] || fail "Duplicate path in manifest: $path"
    listed[$path]=1
    src="$base/files/$path"
    [[ $(realpath -m -- "$src") == "$src" ]] || fail "Unexpected symlink in manifest path: $path"
    # stat prints octal without leading zeros (e.g. 0600 becomes 600).
    printf -v mode '%o' "$((8#$mode))"
    add_file "$src" "juniper-base-files/files/$path" "$mode"
done < "$base/manifest"

# Check all inputs and destination components before writing any files.
copy=() backups=()
differences=false
for i in "${!sources[@]}"; do
    src=${sources[i]}
    dst="$srcpkgs/${paths[i]}"
    [[ -f $src && -r $src ]] || fail "Missing or unreadable input: $src"
    dir=${dst%/*}
    while [[ $dir != "$srcpkgs" ]]; do
        [[ ! -L $dir && ( ! -e $dir || -d $dir ) ]] || fail "Expected a directory at $dir"
        dir=${dir%/*}
    done
    [[ ! -L $dst && ( ! -e $dst || -f $dst ) ]] || fail "Expected a regular file at $dst"
    if [[ -f $dst ]]; then
        actual=$(stat -c '%a' -- "$dst")
        if [[ $actual == "${modes[i]}" ]] && cmp -s "$src" "$dst"; then continue; fi
        if [[ $update == false ]]; then
            echo "sync-packages: $dst differs from $src (staged mode $actual, expected ${modes[i]})" >&2
            differences=true
        else
            backups+=("$i")
        fi
    fi
    copy+=("$i")
done
[[ $differences == false ]] || fail "Review the listed differences, then pass --update to replace the copies."

if (( ${#backups[@]} )); then
    backup=$(mktemp -d "$tree/.juniper-sync-backup.XXXXXXXX")
    for i in "${backups[@]}"; do
        mkdir -p -- "$backup/${paths[i]%/*}"
        cp -p -- "$srcpkgs/${paths[i]}" "$backup/${paths[i]}"
    done
    echo "Saved previous copies in $backup"
fi

for i in "${copy[@]}"; do
    src=${sources[i]}
    dst="$srcpkgs/${paths[i]}"
    echo "Copying $src to $dst"
    install -Dm"${modes[i]}" -- "$src" "$dst"
done
