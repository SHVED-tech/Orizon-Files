"""The data layer of a pane: a QFileSystemModel with thumbnails + the sort/filter proxy (folders first, natural order)."""
import os

from PyQt5.QtCore import (QCollator, QDir, QFileInfo, QLocale, QModelIndex, QObject, QRunnable, QSize,
                          QSortFilterProxyModel, Qt, QThreadPool, pyqtSignal)
from PyQt5.QtGui import QIcon, QImage, QImageReader, QPixmap
from PyQt5.QtWidgets import QFileSystemModel

from . import util
from .theme import folder_icon

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".jpe", ".gif", ".bmp", ".webp", ".svg", ".svgz", ".ico", ".tif", ".tiff",
             ".xpm", ".ppm", ".pgm", ".pbm", ".tga"}
THUMB_MAX_BYTES = 40 * 1024 * 1024
THUMB_SIDE = 256

ThumbRole = Qt.UserRole + 41       # True when the decoration is a real thumbnail of an image
PathRole = QFileSystemModel.FilePathRole
IsDirRole = Qt.UserRole + 42
TrashNameRole = Qt.UserRole + 43   # name in Trash/files (the real file name) for items in the Trash view


class _ThumbSignals(QObject):
    ready = pyqtSignal(str, int, QImage)


class _ThumbJob(QRunnable):
    def __init__(self, path, stamp, sig):
        super().__init__()
        self.path, self.stamp, self.sig = path, stamp, sig

    def run(self):
        try:
            r = QImageReader(self.path)
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and (sz.width() > THUMB_SIDE or sz.height() > THUMB_SIDE):
                sz.scale(THUMB_SIDE, THUMB_SIDE, Qt.KeepAspectRatio)
                r.setScaledSize(sz)
            img = r.read()
            if not img.isNull():
                self.sig.ready.emit(self.path, self.stamp, img)
            else:
                self.sig.ready.emit(self.path, self.stamp, QImage())
        except Exception:
            self.sig.ready.emit(self.path, self.stamp, QImage())


class FsModel(QFileSystemModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(False)
        self.setResolveSymlinks(False)
        self.thumbs_enabled = True
        self.is_trash = False
        self.cut_paths = set()
        self._thumbs = {}            # path -> (stamp, QIcon | None)
        self._pending = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._sig = _ThumbSignals(self)
        self._sig.ready.connect(self._thumb_ready)
        self._special = {k: folder_icon(v) for k, v in util.special_folder_icons().items()}
        self._folder = folder_icon("folder")
        self._trash_cache = {}

    def set_filter_hidden(self, show_hidden):
        flags = QDir.AllEntries | QDir.NoDotAndDotDot | QDir.System
        if show_hidden:
            flags |= QDir.Hidden
        self.setFilter(flags)

    # ----- data -----
    def data(self, index, role=Qt.DisplayRole):
        if index.column() == 0:
            if role == Qt.DecorationRole:
                ic = self._icon_for(index)
                if ic is not None:
                    return ic
            elif role == ThumbRole:
                ent = self._thumbs.get(self.filePath(index))
                return bool(ent and ent[1] is not None)
            elif role == IsDirRole:
                return self.isDir(index)
            elif role == Qt.DisplayRole and self.is_trash:
                real = super().data(index, Qt.DisplayRole)
                name = self._trash_cache.get(real)
                if name is None:
                    orig, _d = util.read_trashinfo(real)
                    name = os.path.basename(orig) if orig else real
                    self._trash_cache[real] = name
                return name
            elif role == TrashNameRole:
                return super().data(index, Qt.DisplayRole)
            elif role == Qt.EditRole and self.is_trash:
                return super().data(index, Qt.DisplayRole)
        elif role == ThumbRole:
            return False
        elif role == Qt.DisplayRole and index.column() == 3:
            dt = self.lastModified(index)
            if dt.isValid():
                return QLocale.system().toString(dt, QLocale.ShortFormat)
        return super().data(index, role)

    def _icon_for(self, index):
        path = self.filePath(index)
        if self.isDir(index):
            return self._special.get(os.path.normpath(path), self._folder)
        if not self.thumbs_enabled:
            return None
        ext = os.path.splitext(path)[1].lower()
        if ext not in IMAGE_EXT:
            return None
        stamp = int(self.lastModified(index).toSecsSinceEpoch())
        ent = self._thumbs.get(path)
        if ent and ent[0] == stamp:
            return ent[1]
        if path not in self._pending and self.size(index) < THUMB_MAX_BYTES:
            self._pending.add(path)
            self._pool.start(_ThumbJob(path, stamp, self._sig))
        return None

    def _thumb_ready(self, path, stamp, img):
        self._pending.discard(path)
        if img.isNull():
            self._thumbs[path] = (stamp, None)
            return
        self._thumbs[path] = (stamp, QIcon(QPixmap.fromImage(img)))
        idx = self.index(path)
        if idx.isValid():
            self.dataChanged.emit(idx, idx, [Qt.DecorationRole, ThumbRole])

    def clear_thumbs(self):
        self._thumbs.clear()

    # ----- helpers -----
    def real_name(self, index):
        """The name on disk (differs from the display name only inside the Trash)."""
        return super().data(index.sibling(index.row(), 0), Qt.DisplayRole)


class SortProxy(QSortFilterProxyModel):
    """Folders first (also when descending), natural number-aware order, live name filter for the shown folder."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pattern = ""
        self.root_path = ""
        self._coll = QCollator()
        self._coll.setNumericMode(True)
        self._coll.setCaseSensitivity(Qt.CaseInsensitive)
        self.setDynamicSortFilter(True)

    def set_pattern(self, text):
        self.pattern = text.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self.pattern:
            return True
        sm = self.sourceModel()
        if sm.filePath(parent) != self.root_path:
            return True
        idx = sm.index(row, 0, parent)
        return self.pattern in str(sm.data(idx, Qt.DisplayRole)).lower()

    def lessThan(self, left, right):
        sm = self.sourceModel()
        asc = self.sortOrder() == Qt.AscendingOrder
        ld, rd = sm.isDir(left), sm.isDir(right)
        if ld != rd:
            return ld if asc else rd
        col = left.column()
        ln, rn = str(sm.data(left.sibling(left.row(), 0), Qt.DisplayRole)), str(sm.data(right.sibling(right.row(), 0), Qt.DisplayRole))
        if col == 1 and not ld:
            a, b = sm.size(left), sm.size(right)
            if a != b:
                return a < b
        elif col == 2:
            a, b = sm.type(left), sm.type(right)
            c = self._coll.compare(a, b)
            if c:
                return c < 0
        elif col == 3:
            a, b = sm.lastModified(left), sm.lastModified(right)
            if a != b:
                return a < b
        return self._coll.compare(ln, rn) < 0
