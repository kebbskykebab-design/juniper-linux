# The login program displays any local /etc/motd through PAM.
case $- in
    *i*)
        if [ -t 0 ] && [ -t 1 ] &&
            [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}${JUNIPER_MOTD_SHOWN:-}" ] &&
            [ ! -e /etc/motd ] && [ ! -L /etc/motd ] &&
            [ ! -e "${HOME:-/}/.hushlogin" ] && [ ! -L "${HOME:-/}/.hushlogin" ] &&
            [ -x /usr/bin/juniper-motd ]; then
            export JUNIPER_MOTD_SHOWN=1
            /usr/bin/juniper-motd || :
        fi
        ;;
esac
