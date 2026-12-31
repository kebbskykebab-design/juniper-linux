#!/bin/sh
# Run inside Juniper with the optional upstream commands on PATH for --all.
set -eu

case "$*" in
	'') optional=false ;;
	--all) optional=true ;;
	*) echo "Usage: $0 [--all]" >&2; exit 2 ;;
esac

. /etc/os-release
test "$ID" = juniper
title="$(id -un)@$(uname -n)"
share=/usr/share/juniper
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

check_owner() {
	owner=$(xbps-query -i -o "$1") || return 1
	test "$(printf '%s\n' "$owner" | wc -l)" -eq 1 &&
		test "${owner%%:*}" = "$(xbps-query -p pkgver "$2")"
}
test "$(command -v pfetch)" = /usr/bin/pfetch
check_owner /usr/bin/pfetch juniper-pfetch
test "$(xbps-query -p architecture juniper-wallpapers)" = noarch
(
	cd /usr/share/backgrounds/juniper
	notice=/usr/share/licenses/juniper-wallpapers/ARTWORK-NOTICE
	printf '%s  %s\n' d76a14420cccde20a82cd9667ab1ecf7415d6f8242e8f4921bdf65bc43f776f2 "$notice" |
		sha256sum --strict --status -c -
	awk '$1 ~ /^[a-z-]+\.jpg$/ {name=$1} $2 == "SHA256" {print $3 "  " name}' "$notice" |
		sha256sum --strict --status -c -
	for image in mountain.jpg old-growth.jpg winter.jpg meadows.jpg juniper.jpg; do
		check_owner "$PWD/$image" juniper-wallpapers
	done
)

check_fetch() {
	name=$1
	logo=$2
	shift 2
	home=$work/$name
	mkdir -p "$home"
	output=$home/output

	# Capture real output in a fresh home with deliberately stale environment labels.
	if ! timeout 30 env -i PATH="$PATH" HOME="$home" TMPDIR="$home" TERM=xterm LC_ALL=C \
		USER=stale-fetch-user HOSTNAME=stale-fetch-host "$@" > "$output" 2> "$home/error"; then
		cat "$output" "$home/error" >&2
		echo "$name failed to run" >&2
		return 1
	fi
	if grep -q "$(printf '\033')" "$output"; then
		echo "$name emitted terminal escapes in a pipe" >&2
		return 1
	fi
	sed -i -E 's/\r//g; s/\x1b\[[0-?]*[ -\/]*[@-~]//g' "$output"

	# Match consecutive rows at the left margin, preserving every pixel and its alignment.
	# Tools can put information after the art or print it underneath.
	if ! awk -v title="$title" -v os="$PRETTY_NAME" '
		NR == FNR { logo[++height] = $0; next }
		{
			if (matched < height) {
				row = logo[matched + 1]
				if (index($0, row) == 1 && substr($0, length(row) + 1, 1) ~ /^ ?$/)
					matched++
				else if (index($0, logo[1]) == 1 && substr($0, length(logo[1]) + 1, 1) ~ /^ ?$/)
					matched = 1
				else
					matched = 0
			}
			for (word = 1; word <= NF; word++)
				if ($word == title) title_ok = 1
			if (sub(/^.*[Oo][Ss]: +/, "") && ($0 == os || index($0, os " ") == 1))
				os_ok = 1
		}
		END { exit !(height && matched == height && title_ok && os_ok) }
	' "$logo" "$output"; then
		cat "$output" >&2
		echo "$name did not print the expected Juniper artwork, hostname and release" >&2
		return 1
	fi
	printf 'Passed fetch output for %s\n' "$name"
}

check_fetch fastfetch "$share/logo.txt" fastfetch
check_fetch juniper-fetch "$share/logo-small.txt" juniper-fetch
check_fetch juniper-pfetch "$share/logo-small.txt" juniper-pfetch
check_fetch pfetch "$share/logo-small.txt" pfetch
check_fetch helper-pfetch "$share/logo-small.txt" juniper-fetch pfetch
printf 'personal art\n' > "$work/personal"
env -i PATH="$PATH" HOME="$work/pfetch" PF_CUSTOM_ASCII="$work/personal" PF_INFO=ascii PF_COLOR=0 \
	pfetch > "$work/override"
grep -Fq 'personal art' "$work/override"

if "$optional"; then
	for tool in neofetch neowofetch screenfetch hyfetch; do
		check_fetch "$tool" "$share/logo-small.txt" juniper-fetch "$tool"
	done
	test ! -e "$work/hyfetch/.config/hyfetch.json"

	# Preserve personal backend arguments and leave the saved configuration untouched.
	user_config=$work/hyfetch-user/settings
	mkdir -p "$user_config" "$work/hyfetch-user/.config"
	sed 's/"backend": "fastfetch",/"backend": "fastfetch", "args": "--structure Title:OS",/' \
		"$share/hyfetch.json" > "$work/hyfetch-config"
	cp "$work/hyfetch-config" "$user_config/hyfetch.json"
	cp "$share/hyfetch.json" "$work/hyfetch-user/.config/hyfetch.json"
	check_fetch hyfetch-user "$share/logo-small.txt" \
		env XDG_CONFIG_HOME="$user_config" juniper-fetch hyfetch
	check_fetch hyfetch-explicit "$share/logo-small.txt" \
		juniper-fetch hyfetch --config-file "$work/hyfetch-config"
	cmp "$work/hyfetch-config" "$user_config/hyfetch.json"
	cmp "$share/hyfetch.json" "$work/hyfetch-user/.config/hyfetch.json"
	grep -Fq 'Uptime:' "$work/hyfetch/output"
	if grep -Fq 'Uptime:' "$work/hyfetch-user/output" "$work/hyfetch-explicit/output"; then
		echo "Hyfetch did not use the saved backend arguments" >&2
		exit 1
	fi
fi
