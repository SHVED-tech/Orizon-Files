"""The application logo (one) and the user-level icon the desktop picks up."""
import os
import shutil

from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QIcon, QImage, QPainter
from PyQt5.QtSvg import QSvgRenderer

from .theme import ASSETS

ICON_SIZES = (16, 22, 24, 32, 48, 64, 96, 128, 256)
ICON_NAME = "orizon-files"


def logo_file(cfg=None):
    return os.path.join(ASSETS, "logos", "files.svg")


def app_icon(cfg=None):
    """The logo as a multi-resolution icon: the bundled PNGs (16..256) plus the SVG, so the task bar picks a sharp size."""
    ic = QIcon()
    d = os.path.join(ASSETS, "appicon")
    for s in ICON_SIZES:
        f = os.path.join(d, "orizon-files-%d.png" % s)
        if os.path.exists(f):
            ic.addFile(f, QSize(s, s))
    ic.addFile(logo_file(), QSize())
    return ic


def render(path, px):
    """The image at px x px as a transparent QImage (null image when it cannot be read)."""
    img = QImage(px, px, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    ok = False
    if path.lower().endswith((".svg", ".svgz")):
        r = QSvgRenderer(path)
        if r.isValid():
            r.render(p, QRectF(0, 0, px, px))
            ok = True
    else:
        src = QImage(path)
        if not src.isNull():
            sc = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawImage((px - sc.width()) // 2, (px - sc.height()) // 2, sc)
            ok = True
    p.end()
    return img if ok else QImage()


def install_user_icon(cfg):
    """Write the chosen logo as ~/.local/share/icons/hicolor/*/apps/orizon-files.* : it overrides the installed
    icon, so the taskbar, the menu and the window list show the same logo. Returns True on success."""
    base = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "icons", "hicolor")
    path = logo_file(cfg)
    try:
        for s in ICON_SIZES:
            img = render(path, s)
            if img.isNull():
                return False
            d = os.path.join(base, "%dx%d" % (s, s), "apps")
            os.makedirs(d, exist_ok=True)
            img.save(os.path.join(d, ICON_NAME + ".png"), "PNG")
        d = os.path.join(base, "scalable", "apps")
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, ICON_NAME + ".svg")
        if path.lower().endswith(".svg"):
            shutil.copyfile(path, target)
        elif os.path.exists(target):
            os.remove(target)
        os.utime(base, None)                    # icon caches notice the change
    except OSError:
        return False
    return True
