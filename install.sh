#!/bin/bash
# ============================================================================
#  Files for ORIZON / Debian 12 — installer
#    sudo ./install.sh              install (dependencies via apt)
#    sudo ./install.sh --default    ...and make Files the default folder handler for the user
#    sudo ./install.sh --no-deps    do not touch apt (dependencies already present)
#  Remove with ./uninstall.sh
# ============================================================================
set -u
G='\033[0;32m'; R='\033[0;31m'; Y='\033[1;33m'; N='\033[0m'
say()  { echo -e "${G}==>${N} $*"; }
warn() { echo -e "${Y}!!${N} $*"; }
die()  { echo -e "${R}ERROR:${N} $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || exec sudo -E "$0" "$@"

DEPS=1; SETDEF=0
for a in "$@"; do
    case "$a" in
        --no-deps) DEPS=0 ;;
        --default) SETDEF=1 ;;
        -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
        *) die "unknown option: $a" ;;
    esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/app"
[ -d "$SRC/orizon_files" ] || die "the app/ folder is missing next to install.sh"

PREFIX=/opt/orizon-files
BIN=/usr/local/bin/orizon-files
DESKTOP=/usr/share/applications/orizon-files.desktop
STATE=/var/lib/orizon-files
TARGET_USER="${ORIZON_USER:-${SUDO_USER:-}}"
[ -n "$TARGET_USER" ] && [ "$TARGET_USER" != root ] || TARGET_USER="$(getent passwd | awk -F: '$3>=1000 && $3<60000 {print $1; exit}')"

if [ -r /etc/os-release ]; then
    . /etc/os-release
    [ "${ID:-}" = debian ] || [ "${ID_LIKE:-}" = debian ] || warn "this is not Debian (${PRETTY_NAME:-unknown}); continuing"
    [ "${VERSION_ID:-}" = 12 ] || warn "built for Debian 12, found ${VERSION_ID:-?}; continuing"
fi

# ---- 1. dependencies -------------------------------------------------------
if [ "$DEPS" = 1 ]; then
    say "Installing dependencies (apt)"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq || warn "apt-get update failed — trying with the cached lists"
    NEED="python3 python3-pyqt5 python3-pyqt5.qtsvg qt5-image-formats-plugins xdg-utils libglib2.0-bin udisks2 p7zip-full"
    apt-get install -y -qq $NEED >/dev/null 2>&1 || apt-get install -y $NEED || die "could not install: $NEED"
    # optional: lets 'Open with' list applications; icons for the sidebar
    apt-get install -y -qq python3-gi gir1.2-glib-2.0 >/dev/null 2>&1 || warn "python3-gi not installed: 'Open with' will offer only the chooser"
    apt-get install -y -qq papirus-icon-theme >/dev/null 2>&1 || true
fi
python3 -c "import PyQt5.QtWidgets, PyQt5.QtSvg" 2>/dev/null || die "PyQt5 is missing (python3-pyqt5, python3-pyqt5.qtsvg). Run without --no-deps."

# ---- 2. files --------------------------------------------------------------
say "Installing to $PREFIX"
rm -rf "$PREFIX"
mkdir -p "$PREFIX" "$STATE"
cp -r "$SRC/orizon_files" "$SRC/assets" "$PREFIX/"
find "$PREFIX" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null
find "$PREFIX" -type d -exec chmod 755 {} + ; find "$PREFIX" -type f -exec chmod 644 {} +
python3 -m compileall -q "$PREFIX/orizon_files" >/dev/null 2>&1 || true

cat > "$BIN" <<'EOT'
#!/bin/sh
# Files for ORIZON
export PYTHONPATH=/opt/orizon-files${PYTHONPATH:+:$PYTHONPATH}
exec python3 -m orizon_files "$@"
EOT
chmod 755 "$BIN"

# ---- 3. icons + menu entry ---------------------------------------------------
say "Icons and menu entry"
for s in 16 22 24 32 48 64 96 128 256; do
    d="/usr/share/icons/hicolor/${s}x${s}/apps"; mkdir -p "$d"
    install -m 644 "$SRC/assets/appicon/orizon-files-$s.png" "$d/orizon-files.png"
done
mkdir -p /usr/share/icons/hicolor/scalable/apps
install -m 644 "$SRC/assets/appicon/orizon-files.svg" /usr/share/icons/hicolor/scalable/apps/orizon-files.svg

cat > "$DESKTOP" <<'EOT'
[Desktop Entry]
Type=Application
Version=1.0
Name=Files
Name[ru]=Файлы
GenericName=File Manager
GenericName[ru]=Файловый менеджер
Comment=Browse and organize your files
Comment[ru]=Просмотр и управление файлами
Exec=orizon-files %U
TryExec=orizon-files
Icon=orizon-files
Terminal=false
StartupNotify=true
StartupWMClass=orizon-files
Categories=System;FileTools;FileManager;Utility;
Keywords=files;folders;explorer;manager;файлы;папки;проводник;
MimeType=inode/directory;x-scheme-handler/trash;
Actions=new-window;trash;

[Desktop Action new-window]
Name=New Window
Name[ru]=Новое окно
Exec=orizon-files --new-window

[Desktop Action trash]
Name=Trash
Name[ru]=Корзина
Exec=orizon-files trash:///
EOT
chmod 644 "$DESKTOP"
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t /usr/share/icons/hicolor 2>/dev/null
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications 2>/dev/null
command -v kbuildsycoca5 >/dev/null && [ -n "$TARGET_USER" ] && runuser -u "$TARGET_USER" -- kbuildsycoca5 >/dev/null 2>&1

# ---- 4. default folder handler (optional) --------------------------------------
if [ "$SETDEF" = 1 ] && [ -n "$TARGET_USER" ]; then
    say "Making Files the default folder handler for $TARGET_USER"
    prev="$(runuser -u "$TARGET_USER" -- xdg-mime query default inode/directory 2>/dev/null)"
    [ -n "$prev" ] && [ "$prev" != orizon-files.desktop ] && echo "$TARGET_USER:$prev" > "$STATE/previous-default"
    runuser -u "$TARGET_USER" -- xdg-mime default orizon-files.desktop inode/directory || warn "xdg-mime failed"
    runuser -u "$TARGET_USER" -- xdg-mime default orizon-files.desktop x-scheme-handler/trash 2>/dev/null || true
fi

echo "$(date -Is)" > "$STATE/installed"
say "Done. Start it from the menu (\"Files\") or run: orizon-files"
[ "$SETDEF" = 1 ] || echo "   To open folders with it by default: sudo ./install.sh --no-deps --default"
