#!/bin/bash
# ============================================================================
#  Files for ORIZON / Debian 12 — uninstaller
#    sudo ./uninstall.sh            remove the program, menu entry and icons
#    sudo ./uninstall.sh --purge    ...and the user's settings (~/.config/orizon-files, cache)
#  Packages installed by install.sh (python3-pyqt5 ...) are left alone: other programs may use them.
# ============================================================================
set -u
G='\033[0;32m'; Y='\033[1;33m'; N='\033[0m'
say()  { echo -e "${G}==>${N} $*"; }
[ "$(id -u)" -eq 0 ] || exec sudo -E "$0" "$@"
PURGE=0
for a in "$@"; do
    case "$a" in
        --purge) PURGE=1 ;;
        -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
        *) echo "unknown option: $a" >&2; exit 1 ;;
    esac
done
STATE=/var/lib/orizon-files
TARGET_USER="${ORIZON_USER:-${SUDO_USER:-}}"

# give the folder handler back (only if it is still ours)
if [ -f "$STATE/previous-default" ] || [ -n "$TARGET_USER" ]; then
    u="${TARGET_USER:-}"; prev=""
    if [ -f "$STATE/previous-default" ]; then u="$(cut -d: -f1 "$STATE/previous-default")"; prev="$(cut -d: -f2- "$STATE/previous-default")"; fi
    if [ -n "$u" ] && id "$u" >/dev/null 2>&1; then
        cur="$(runuser -u "$u" -- xdg-mime query default inode/directory 2>/dev/null)"
        if [ "$cur" = orizon-files.desktop ]; then
            say "Restoring the default folder handler for $u: ${prev:-<system default>}"
            if [ -n "$prev" ]; then runuser -u "$u" -- xdg-mime default "$prev" inode/directory
            else
                f="$(getent passwd "$u" | cut -d: -f6)/.config/mimeapps.list"
                [ -f "$f" ] && sed -i '/^inode\/directory=orizon-files\.desktop;\?$/d' "$f"
                [ -f "$f" ] && sed -i '/^x-scheme-handler\/trash=orizon-files\.desktop;\?$/d' "$f"
            fi
        fi
    fi
fi

say "Removing files"
rm -rf /opt/orizon-files
rm -f /usr/local/bin/orizon-files /usr/share/applications/orizon-files.desktop
for s in 16 22 24 32 48 64 96; do rm -f "/usr/share/icons/hicolor/${s}x${s}/apps/orizon-files.png"; done
rm -f /usr/share/icons/hicolor/scalable/apps/orizon-files.svg
rm -rf "$STATE"
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t /usr/share/icons/hicolor 2>/dev/null
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications 2>/dev/null
[ -n "$TARGET_USER" ] && command -v kbuildsycoca5 >/dev/null && runuser -u "$TARGET_USER" -- kbuildsycoca5 >/dev/null 2>&1

if [ "$PURGE" = 1 ]; then
    for home in $(getent passwd | awk -F: '$3>=1000 && $3<60000 {print $6}'); do
        rm -rf "$home/.config/orizon-files" "$home/.cache/orizon-files"
        rm -f "$home"/.local/share/icons/hicolor/*/apps/orizon-files.png "$home/.local/share/icons/hicolor/scalable/apps/orizon-files.svg"
    done
    say "User settings removed"
fi
say "Files has been removed."
