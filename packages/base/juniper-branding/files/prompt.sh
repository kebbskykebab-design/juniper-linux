# Bash expands the user, current hostname, directory and privilege marker at each prompt.
case $- in
    *i*) if [ -n "${BASH_VERSION:-}" ]; then
             case ${PS1-} in
                 '\s-\v\$ '|'-\s-\v\$ '| '') PS1='[\u@\h \W]\$ ' ;;
             esac
         fi ;;
esac
