#!/usr/bin/env bash
# Removes TRINITY OS program files and services. Your data (~/.trinity and your files) is kept unless --purge.
set -e; [ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
systemctl disable --now trinity-session trinity-core 2>/dev/null || true; systemctl enable getty@tty1 2>/dev/null || true
rm -f /etc/systemd/system/trinity-*.service /usr/local/bin/trinity /usr/share/applications/trinity.desktop; rm -rf /opt/trinity /etc/trinity; systemctl daemon-reload
[ "${1:-}" = "--purge" ] && for h in /home/*; do rm -rf "$h/.trinity"; done
echo "TRINITY removed."
