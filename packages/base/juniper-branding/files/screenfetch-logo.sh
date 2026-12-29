# Screenfetch 3.9.1 sources -a before printing the fields in -n text mode.
# Print the grid here to avoid the random row shuffle in its ASCII compositor.
distro_more=$( . /etc/os-release; printf '%s' "$PRETTY_NAME" )
while IFS= read -r juniper_line; do
	if [[ -t 1 && ${TERM:-dumb} != dumb && ! -v NO_COLOR ]]; then
		juniper_line=$'\033[32m'"${juniper_line//o/$'\033[94mo\033[32m'}"$'\033[0m'
	fi
	printf '%s\n' "$juniper_line" || exit 1
done < /usr/share/juniper/logo-small.txt || exit 1
unset juniper_line
