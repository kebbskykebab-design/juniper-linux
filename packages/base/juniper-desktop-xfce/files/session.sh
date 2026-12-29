#!/bin/sh
# Scope these defaults to the Juniper X11 session. XDG_CONFIG_HOME takes precedence.
if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    exec dbus-run-session -- "$0" "$@"
fi
export XDG_CONFIG_DIRS="/usr/share/juniper/xdg:${XDG_CONFIG_DIRS:-/etc/xdg}"
dbus-update-activation-environment XDG_CONFIG_DIRS
# Xfdesktop uses the XRandR connector name in its per-monitor wallpaper key.
# Existing users may have chosen a solid color, cycling, or separate workspaces.
if [ ! -e "${XDG_CONFIG_HOME:-$HOME/.config}/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml" ] &&
   ! xfconf-query -c xfce4-desktop -l 2>/dev/null | grep -q '^/backdrop/'; then
    image=/usr/share/backgrounds/juniper/juniper.jpg
    style=4  # Scaled to fit, preserving the whole photograph.
    if [ ! -s "$image" ] || [ ! -r "$image" ]; then
        image=/usr/share/backgrounds/juniper/ridgeline.svg
        style=5
    fi
    xrandr --query | awk '$2=="connected" {print $1}' | while read -r output; do
        property="/backdrop/screen0/monitor$output/workspace0"
        xfconf-query -c xfce4-desktop -p "$property/image-style" -n -t int -s "$style"
        xfconf-query -c xfce4-desktop -p "$property/last-image" \
            -n -t string -s "$image"
    done
    xfconf-query -c xfce4-desktop -p /backdrop/single-workspace-mode -n -t bool -s true
fi
exec startxfce4 "$@"
