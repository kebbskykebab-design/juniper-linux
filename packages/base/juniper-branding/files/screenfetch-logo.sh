# Screenfetch sources this to render the same compact grid as Pfetch.
distro_more=$( . /etc/os-release; printf '%s' "$PRETTY_NAME" )
startline=0
logowidth=0
mapfile -t fulloutput < /usr/share/juniper/logo-small.txt
for juniper_row in "${fulloutput[@]}"; do
	if (( ${#juniper_row} > logowidth )); then
		logowidth=${#juniper_row}
	fi
done
logowidth=$((logowidth + 3))
for juniper_row in "${!fulloutput[@]}"; do
	printf -v "fulloutput[$juniper_row]" '%-*s%%s' "$logowidth" "${fulloutput[$juniper_row]}"
done
unset juniper_row
