# Free-VPN: a short status block at every console or SSH login. The watchdog keeps it in
# /run/freevpn/status, so showing it costs nothing and logging in stays instant.
case $- in
    *i*) [ -r /run/freevpn/status ] && cat /run/freevpn/status ;;
esac
