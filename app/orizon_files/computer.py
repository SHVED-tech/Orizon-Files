"""'This PC': the standard folders and the drives as tiles with a usage bar (like Windows' This PC)."""
import os

from PyQt5.QtCore import QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter
from PyQt5.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from . import util
from .i18n import _
from .theme import folder_icon

DRIVE_W, DRIVE_H = 290, 84
FOLDER_W, FOLDER_H = 230, 52


class Tile(QWidget):
    """One folder or drive. `info` is a dict: loc, name, icon, and for drives dev/path/frac/label."""
    activated = pyqtSignal(object)
    picked = pyqtSignal(object)
    context = pyqtSignal(object, object)          # info, global position

    def __init__(self, info, theme, parent=None):
        super().__init__(parent)
        self.info, self.theme = info, theme
        self.selected = False
        self._hover = False
        self.drive = info.get("kind") in ("drive", "mountme")
        self.setFixedSize(DRIVE_W if self.drive else FOLDER_W, DRIVE_H if self.drive else FOLDER_H)
        self.setMouseTracking(True)
        self.setToolTip(info.get("tip", ""))
        self.setFocusPolicy(Qt.NoFocus)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() in (Qt.LeftButton, Qt.RightButton):
            self.picked.emit(self)
        if e.button() == Qt.RightButton:
            self.context.emit(self.info, e.globalPos())

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.activated.emit(self.info)

    def paintEvent(self, e):
        t, info = self.theme, self.info
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.selected or self._hover:
            c = QColor(t.accent)
            if self.selected:
                c.setAlpha(72 if t.dark else 56)
            else:
                c = QColor(255, 255, 255, 16) if t.dark else QColor(0, 0, 0, 13)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 8, 8)
        icon = info.get("icon")
        isz = 44 if self.drive else 32
        x0 = 12
        if isinstance(icon, QIcon) and not icon.isNull():
            pm = icon.pixmap(QSize(isz, isz))
            dpr = pm.devicePixelRatio() or 1.0
            p.drawPixmap(QRectF(x0, (self.height() - pm.height() / dpr) / 2.0, pm.width() / dpr, pm.height() / dpr),
                         pm, QRectF(0, 0, pm.width(), pm.height()))
        tx = x0 + isz + 12
        tw = self.width() - tx - 12
        p.setPen(t.text)
        f = QFont(self.font())
        fm = QFontMetrics(f)
        if not self.drive:
            p.setFont(f)
            p.drawText(QRect(tx, 0, tw, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(info["name"], Qt.ElideRight, tw))
            p.end()
            return
        p.setFont(f)
        p.drawText(QRect(tx, 12, tw, 20), Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(info["name"], Qt.ElideRight, tw))
        frac = info.get("frac")
        if frac is not None:
            bar = QRectF(tx, 38, tw, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 34) if t.dark else QColor(0, 0, 0, 26))
            p.drawRoundedRect(bar, 4, 4)
            p.setBrush(QColor(t.c["danger"] if frac > 0.9 else t.accent))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(8.0, bar.width() * frac), bar.height()), 4, 4)
        small = QFont(f)
        small.setPointSizeF(max(7.5, f.pointSizeF() * 0.9))
        p.setFont(small)
        p.setPen(t.muted)
        p.drawText(QRect(tx, 52, tw, 18), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(small).elidedText(info.get("label", ""), Qt.ElideRight, tw))
        p.end()


class ComputerView(QScrollArea):
    locationRequested = pyqtSignal(str)        # a folder / drive path, 'mount:/dev/x', ...
    driveContext = pyqtSignal(object, object)  # info, global position

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setObjectName("ComputerView")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.body.setObjectName("ComputerBody")
        self.setWidget(self.body)
        self.col = QVBoxLayout(self.body)
        self.col.setContentsMargins(24, 18, 24, 24)
        self.col.setSpacing(10)
        self._sections = []                    # [(title label, grid, tiles)]
        self._tiles = []
        self._cols = 0
        self.refresh()

    # ------------------------------------------------------------------ data
    def _icon(self, names, glyph):
        for n in names.split("|"):
            ic = QIcon.fromTheme(n)
            if not ic.isNull():
                return ic
        return self.theme.icon(glyph)

    def _collect(self):
        folders = [dict(kind="folder", loc=path, name=label, icon=folder_icon(kind), tip=path)
                   for _k, label, path, kind in util.standard_places() if os.path.isdir(path)]
        drives = []
        for name, path, dev, total, free in util.volumes():
            frac = 0.0 if not total else (total - free) / float(total)
            label = _("Free: {free} of {total}").format(free=util.human_size(free), total=util.human_size(total))
            drives.append(dict(kind="drive", loc=path, name=name, path=path, dev=dev, frac=frac, label=label, tip=path,
                               icon=self._icon("drive-harddisk" if path == "/" else "drive-removable-media|drive-harddisk", "of-drive")))
        for label, dev in util.unmounted_partitions():
            drives.append(dict(kind="mountme", loc="mount:" + dev, name=label, path="", dev=dev, frac=None,
                               label=_("Not mounted"), tip=dev,
                               icon=self._icon("drive-removable-media|drive-harddisk", "of-drive")))
        return folders, drives

    def refresh(self):
        keep = self.selected_loc()
        while self.col.count():
            it = self.col.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._sections, self._tiles = [], []
        folders, drives = self._collect()
        for title, items in ((_("Folders"), folders), (_("Devices"), drives)):
            if not items:
                continue
            lb = QLabel(title, self.body)
            lb.setObjectName("setTitle")
            self.col.addWidget(lb)
            holder = QWidget(self.body)
            grid = QGridLayout(holder)
            grid.setContentsMargins(0, 0, 0, 8)
            grid.setSpacing(8)
            tiles = []
            for info in items:
                tl = Tile(info, self.theme, holder)
                tl.activated.connect(lambda i: self.locationRequested.emit(i["loc"]))
                tl.picked.connect(self._pick)
                tl.context.connect(lambda i, pos: self.driveContext.emit(i, pos))
                tl.selected = info["loc"] == keep
                tiles.append(tl)
            self.col.addWidget(holder)
            self._sections.append((grid, tiles))
            self._tiles += tiles
        self.col.addStretch(1)
        self._cols = 0
        self._layout_tiles()

    def count(self):
        return len(self._tiles)

    def selected_loc(self):
        for t in self._tiles:
            if t.selected:
                return t.info["loc"]
        return ""

    def _pick(self, tile):
        for t in self._tiles:
            t.selected = t is tile
            t.update()

    # ------------------------------------------------------------------ layout
    def _layout_tiles(self):
        width = max(1, self.viewport().width() - 48)
        for grid, tiles in self._sections:
            if not tiles:
                continue
            cell = tiles[0].width() + grid.spacing()
            cols = max(1, (width + grid.spacing()) // cell)
            while grid.count():
                grid.takeAt(0)
            for c in range(40):
                grid.setColumnStretch(c, 0)
            for i, tl in enumerate(tiles):
                grid.addWidget(tl, i // cols, i % cols, Qt.AlignLeft | Qt.AlignTop)
            grid.setColumnStretch(cols, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_tiles()

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
