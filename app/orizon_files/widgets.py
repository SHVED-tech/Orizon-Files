"""Reusable widgets: item delegate, the two views, breadcrumb address bar, sidebar, title-bar pieces, details pane."""
import os

from PyQt5.QtCore import (QMimeData, QDateTime, QDir, QEvent, QItemSelection, QItemSelectionModel, QLocale, QModelIndex, QPoint, QRect,
                          QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal)
from PyQt5.QtGui import (QDrag, QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap,
                         QTextLayout, QTextOption)
from PyQt5.QtWidgets import (QAbstractItemView, QCompleter, QFileSystemModel, QFrame, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QListView, QSizePolicy, QStackedLayout,
                             QStyle, QStyledItemDelegate, QToolButton, QTreeView, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget, QApplication)

from . import util
from .fsmodel import IsDirRole, PathRole, ThumbRole
from .i18n import _
from .theme import folder_icon, make_menu

NameRole = Qt.DisplayRole


# ---------------------------------------------------------------- helpers
def icon_pixmap(icon, size, widget, mode=QIcon.Normal):
    win = widget.window().windowHandle() if widget is not None and widget.window() else None
    if win is not None:
        return icon.pixmap(win, QSize(size, size), mode)
    return icon.pixmap(QSize(size, size), mode)


def wrap_lines(text, font, width, max_lines=2):
    """Break text into at most max_lines lines of `width` px; the last line is middle-elided (keeps the extension)."""
    fm = QFontMetrics(font)
    if fm.horizontalAdvance(text) <= width:
        return [text]
    tl = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    tl.setTextOption(opt)
    spans = []
    tl.beginLayout()
    while True:
        ln = tl.createLine()
        if not ln.isValid():
            break
        ln.setLineWidth(width)
        spans.append((ln.textStart(), ln.textLength()))
        if len(spans) > 40:
            break
    tl.endLayout()
    if len(spans) <= max_lines:
        return [text[s:s + n].rstrip() for s, n in spans]
    lines = [text[s:s + n].rstrip() for s, n in spans[:max_lines - 1]]
    rest = text[spans[max_lines - 1][0]:]
    lines.append(fm.elidedText(rest, Qt.ElideMiddle, width))
    return lines


def drop_urls(mime):
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]


def default_move(urls, target):
    """Same volume -> move, otherwise copy (Windows and GNOME behave the same)."""
    try:
        tdev = os.stat(target).st_dev
        return all(os.stat(u).st_dev == tdev for u in urls if os.path.lexists(u))
    except OSError:
        return False


def drop_is_move(event, urls, target):
    mods = event.keyboardModifiers()
    if mods & Qt.ControlModifier:
        return False
    if mods & Qt.ShiftModifier:
        return True
    return default_move(urls, target)


# ---------------------------------------------------------------- delegates
class RenameDelegate(QStyledItemDelegate):
    """Inline rename: selects the base name (not the extension) and reports a failed rename."""
    renameFailed = pyqtSignal(str)
    renamed = pyqtSignal(str, str)           # old full path, new full path (for Undo)

    def setEditorData(self, editor, index):
        super().setEditorData(editor, index)
        if isinstance(editor, QLineEdit):
            txt = editor.text()
            n = txt.rfind(".")
            if n > 0 and not index.data(IsDirRole):
                editor.setSelection(0, n)
            else:
                editor.selectAll()

    def setModelData(self, editor, model, index):
        if not isinstance(editor, QLineEdit):
            return super().setModelData(editor, model, index)
        new = editor.text().strip()
        old = str(index.data(Qt.EditRole) or "")
        if not new or new == old:
            return
        if "/" in new or new in (".", ".."):
            self.renameFailed.emit(_("Could not rename the item."))
            return
        path = index.data(PathRole) or ""
        if not model.setData(index, new, Qt.EditRole):
            self.renameFailed.emit(_("Could not rename the item."))
        elif path:
            self.renamed.emit(path, os.path.join(os.path.dirname(path), new))


class IconDelegate(RenameDelegate):
    """Win11-style tiles: rounded hover/selection, big icon, up to two lines of name. List mode: icon + name row."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme

    def _colors(self):
        acc = QColor(self.theme.accent)
        sel = QColor(acc)
        sel.setAlpha(72 if self.theme.dark else 56)
        selhov = QColor(acc)
        selhov.setAlpha(105 if self.theme.dark else 84)
        hov = QColor(255, 255, 255, 16) if self.theme.dark else QColor(0, 0, 0, 13)
        return sel, selhov, hov

    def sizeHint(self, opt, idx):
        view = opt.widget
        if isinstance(view, QListView) and view.viewMode() == QListView.IconMode:
            g = view.gridSize()
            return QSize(g.width() - 8, g.height() - 8)
        return QSize(230, 34)

    def paint(self, p, opt, idx):
        view = opt.widget
        sel_c, selhov_c, hov_c = self._colors()
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        rect = opt.rect.adjusted(2, 2, -2, -2)
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        path = idx.data(PathRole) or ""
        name = str(idx.data(Qt.DisplayRole) or "")
        model = idx.model()
        cut = False
        m = model
        while hasattr(m, "sourceModel"):
            m = m.sourceModel()
        if getattr(m, "cut_paths", None) and path in m.cut_paths:
            cut = True
        if name.startswith(".") or cut:
            p.setOpacity(0.5)
        if selected or hover:
            col = (selhov_c if hover else sel_c) if selected else hov_c
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(rect), 8, 8)
        icon = idx.data(Qt.DecorationRole)
        is_thumb = bool(idx.data(ThumbRole))
        icon_mode = isinstance(view, QListView) and view.viewMode() == QListView.IconMode
        if icon_mode:
            s = view.iconSize().width()
            box = QRect(rect.x() + (rect.width() - s) // 2, rect.y() + 8, s, s)
            self._draw_icon(p, icon, box, is_thumb, view)
            tw = rect.width() - 8
            lines = wrap_lines(name, opt.font, tw, 2)
            fm = QFontMetrics(opt.font)
            y = box.bottom() + 8
            p.setPen(self.theme.text)
            p.setFont(opt.font)
            for ln in lines:
                p.drawText(QRect(rect.x() + 4, y, tw, fm.height()), Qt.AlignHCenter | Qt.AlignTop, ln)
                y += fm.height()
        else:
            s = view.iconSize().width() if isinstance(view, QListView) else 22
            box = QRect(rect.x() + 8, rect.y() + (rect.height() - s) // 2, s, s)
            self._draw_icon(p, icon, box, is_thumb, view)
            fm = QFontMetrics(opt.font)
            tr = QRect(box.right() + 10, rect.y(), rect.right() - box.right() - 16, rect.height())
            p.setPen(self.theme.text)
            p.setFont(opt.font)
            p.drawText(tr, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(name, Qt.ElideMiddle, tr.width()))
        p.restore()

    def _draw_icon(self, p, icon, box, is_thumb, view):
        if not isinstance(icon, QIcon) or icon.isNull():
            return
        pm = icon_pixmap(icon, box.width(), view)
        if pm.isNull():
            return
        dpr = pm.devicePixelRatio() or 1.0
        w, h = pm.width() / dpr, pm.height() / dpr
        if is_thumb:
            sc = min(box.width() / w, box.height() / h, 1.0) if w and h else 1.0
            w, h = w * sc, h * sc
            r = QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h)
            clip = QPainterPath()
            clip.addRoundedRect(r, 6, 6)
            p.save()
            p.setClipPath(clip)
            p.drawPixmap(r, pm, QRectF(0, 0, pm.width(), pm.height()))
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 40) if self.theme.dark else QColor(0, 0, 0, 40), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 6, 6)
        else:
            p.drawPixmap(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), pm,
                         QRectF(0, 0, pm.width(), pm.height()))

    def updateEditorGeometry(self, editor, opt, idx):
        view = opt.widget
        if isinstance(view, QListView) and view.viewMode() == QListView.IconMode:
            r = opt.rect
            s = view.iconSize().width()
            editor.setGeometry(QRect(r.x() + 2, r.y() + 8 + s + 6, r.width() - 4, 28))
        else:
            super().updateEditorGeometry(editor, opt, idx)


# ---------------------------------------------------------------- views
class _ViewMixin:
    """Shared drag-and-drop / zoom behaviour; the concrete classes declare the signals."""

    # ---- rubber band: drag on empty space to select several items (drawn here, in the accent colour, in every view)
    _band = None                 # (start point in content coordinates, selection to keep) while dragging
    _band_rect = QRect()
    _full_rows = False           # details view: a row is hit anywhere along its width

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.indexAt(e.pos()).isValid() and self.selectionModel() is not None:
            self.setFocus()
            keep = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
            sm = self.selectionModel()
            base = QItemSelection(sm.selection()) if keep else QItemSelection()
            if not keep:
                sm.clearSelection()
            off = QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self._band = (e.pos() + off, base)
            self._band_rect = QRect()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._band is not None and (e.buttons() & Qt.LeftButton):
            self._band_update(e.pos())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._band is not None and e.button() == Qt.LeftButton:
            self._band = None
            self._band_rect = QRect()
            self.viewport().update()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def _band_update(self, pos):
        origin, base = self._band
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        h = self.viewport().height()
        if pos.y() < 0:                                   # dragging past an edge scrolls
            vs.setValue(vs.value() + max(-40, pos.y()))
        elif pos.y() > h:
            vs.setValue(vs.value() + min(40, pos.y() - h))
        rect = QRect(origin - QPoint(hs.value(), vs.value()), pos).normalized()
        self._band_rect = rect
        model, root = self.model(), self.rootIndex()
        sel = QItemSelection(base)
        last = model.columnCount(root) - 1 if self._full_rows else 0
        vw = self.viewport().width()
        for r in range(model.rowCount(root)):
            ix = model.index(r, 0, root)
            vr = self.visualRect(ix)
            if self._full_rows:
                vr = QRect(0, vr.top(), vw, vr.height())
            if vr.intersects(rect):
                sel.select(ix, model.index(r, max(0, last), root))
        self.selectionModel().select(sel, QItemSelectionModel.ClearAndSelect)
        self.viewport().update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._band is not None and not self._band_rect.isNull():
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.Antialiasing, True)
            acc = QColor(self.theme.accent)
            fill = QColor(acc)
            fill.setAlpha(55)
            p.setBrush(fill)
            p.setPen(QPen(acc, 1))
            p.drawRoundedRect(QRectF(self._band_rect).adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
            p.end()

    def _setup_common(self):
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setMouseTracking(True)
        self.drop_enabled = True
        self.root_path = ""

    def _drop_target(self, pos):
        idx = self.indexAt(pos)
        if idx.isValid() and idx.data(IsDirRole):
            return idx.data(PathRole)
        return self.root_path

    def dragEnterEvent(self, e):
        if self.drop_enabled and e.mimeData().hasUrls():
            e.setDropAction(Qt.MoveAction if (e.keyboardModifiers() & Qt.ShiftModifier) else Qt.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self.drop_enabled and e.mimeData().hasUrls():
            e.accept()
        else:
            e.ignore()

    def dropEvent(self, e):
        if not (self.drop_enabled and e.mimeData().hasUrls()):
            e.ignore()
            return
        urls = drop_urls(e.mimeData())
        target = self._drop_target(e.pos())
        if urls and target:
            self.dropRequested.emit(urls, target, drop_is_move(e, urls, target))
        e.setDropAction(Qt.CopyAction)        # we do the work ourselves: the source must not remove anything
        e.accept()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomRequested.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.AltModifier:
            self.openRequested.emit()
            return
        super().keyPressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton and self.indexAt(e.pos()).isValid():
            self.openRequested.emit()
            return
        super().mouseDoubleClickEvent(e)


class FileIconView(_ViewMixin, QListView):
    dropRequested = pyqtSignal(list, str, bool)
    zoomRequested = pyqtSignal(int)
    openRequested = pyqtSignal()

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self._setup_common()
        self.setUniformItemSizes(True)
        self.setItemDelegate(IconDelegate(theme, self))
        self.setResizeMode(QListView.Adjust)
        self.setSpacing(2)
        self.setWordWrap(True)
        self.setLayoutMode(QListView.Batched)
        self.setBatchSize(200)
        self.set_mode("icons", 72)

    def set_mode(self, mode, size):
        if mode == "list":
            self.setViewMode(QListView.ListMode)
            self.setFlow(QListView.TopToBottom)
            self.setWrapping(True)
            self.setIconSize(QSize(20, 20))
            self.setGridSize(QSize(250, 34))
            self.setMovement(QListView.Static)
        else:
            self.setViewMode(QListView.IconMode)
            self.setMovement(QListView.Static)
            self.setWrapping(True)
            self.setIconSize(QSize(size, size))
            self.setGridSize(QSize(max(108, size + 48), size + 64))
        self.scheduleDelayedItemsLayout()


class FileDetailsView(_ViewMixin, QTreeView):
    dropRequested = pyqtSignal(list, str, bool)
    zoomRequested = pyqtSignal(int)
    openRequested = pyqtSignal()

    _full_rows = True

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self._setup_common()
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSortingEnabled(True)
        self.setIconSize(QSize(22, 22))
        self.setIndentation(0)
        self.rename_delegate = RenameDelegate(self)
        self.setItemDelegateForColumn(0, self.rename_delegate)

    def setup_header(self):
        h = self.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Interactive)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        h.setSortIndicatorShown(True)
        h.setSectionsClickable(True)
        h.setMinimumSectionSize(70)
        self.setColumnWidth(1, 100)
        self.setColumnWidth(2, 170)
        self.setColumnWidth(3, 190)


# ---------------------------------------------------------------- address bar
class AddressBar(QFrame):
    navigate = pyqtSignal(str)
    dropRequested = pyqtSignal(list, str, bool)

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setObjectName("AddrBar")
        self.theme = theme
        self.path = ""
        self.setAcceptDrops(True)
        self.setMinimumHeight(36)
        self._lay = QStackedLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._crumbs = _CrumbArea(self)
        self._crumbs.clickedEmpty.connect(self.start_edit)
        self._crumbs.navigate.connect(self.navigate)
        self._edit = QLineEdit(self)
        self._edit.setFrame(False)
        self._edit.returnPressed.connect(self._commit)
        self._edit.installEventFilter(self)
        self._compl_model = QFileSystemModel(self)
        self._compl_model.setFilter(QDir.Dirs | QDir.NoDotAndDotDot)
        self._compl_model.setRootPath("/")
        self._compl = QCompleter(self._compl_model, self)
        self._compl.setCaseSensitivity(Qt.CaseSensitive)
        self._edit.setCompleter(self._compl)
        self._lay.addWidget(self._crumbs)
        self._lay.addWidget(self._edit)
        self._lay.setCurrentWidget(self._crumbs)

    # ---- edit mode
    def start_edit(self):
        self._edit.setText(self.path if self.path != util.TRASH_URI else util.TRASH_URI)
        self._lay.setCurrentWidget(self._edit)
        self._edit.setFocus()
        self._edit.selectAll()

    def stop_edit(self):
        self._lay.setCurrentWidget(self._crumbs)

    def _commit(self):
        txt = self._edit.text()
        self.stop_edit()
        self.navigate.emit(util.parse_location(txt))

    def eventFilter(self, obj, ev):
        if obj is self._edit:
            if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
                self.stop_edit()
                return True
            if ev.type() == QEvent.FocusOut and not self._compl.popup().isVisible():
                self.stop_edit()
        return super().eventFilter(obj, ev)

    # ---- breadcrumbs
    def set_path(self, path):
        self.path = path
        self._crumbs.set_path(path, self.theme)
        self.stop_edit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.accept()

    def dropEvent(self, e):
        urls = drop_urls(e.mimeData())
        if urls and self.path and os.path.isdir(self.path):
            self.dropRequested.emit(urls, self.path, drop_is_move(e, urls, self.path))
        e.setDropAction(Qt.CopyAction)
        e.accept()


class _CrumbArea(QWidget):
    navigate = pyqtSignal(str)
    clickedEmpty = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(6, 0, 6, 0)
        self._lay.setSpacing(0)
        self._items = []                 # [(sep button or None, crumb button, path)]
        self._more = None
        self._theme = None
        self._path = ""

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clickedEmpty.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit)

    def _segments(self, path):
        if path == util.COMPUTER_URI:
            return [(_("This PC"), util.COMPUTER_URI, "computer")]
        if path == util.TRASH_URI or util.is_trash_path(path):
            return [(_("Trash"), util.TRASH_URI, "user-trash")]
        home = os.path.expanduser("~")
        segs = []
        p = os.path.normpath(path)
        if p == home or p.startswith(home + os.sep):
            segs.append((_("Home"), home, "user-home"))
            rest = p[len(home):].strip(os.sep)
            cur = home
        else:
            segs.append(("/", "/", "drive-harddisk"))
            rest = p.strip(os.sep)
            cur = "/"
        for part in [x for x in rest.split(os.sep) if x]:
            cur = os.path.join(cur, part)
            segs.append((part, cur, None))
        return segs

    def set_path(self, path, theme):
        self._theme = theme
        self._path = path
        while self._lay.count():
            it = self._lay.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().setParent(None)
                it.widget().deleteLater()
        self._items = []
        if self._more is not None:
            self._more = None
        segs = self._segments(path)
        for i, (label, p, icon) in enumerate(segs):
            sep = None
            if i > 0:
                sep = QToolButton(self)
                sep.setObjectName("CrumbSep")
                sep.setIcon(theme.icon("crumb-sep", theme.mix(theme.c["text"], theme.c["field"], 0.25)))
                sep.setIconSize(QSize(16, 16))
                sep.setAutoRaise(True)
                sep.setFocusPolicy(Qt.NoFocus)
                sep.setStyleSheet("QToolButton{padding:6px 1px;}")
                sep.clicked.connect(lambda _c=False, prev=segs[i - 1][1], b=sep: self._pop(prev, b))
                self._lay.addWidget(sep)
            b = QToolButton(self)
            b.setObjectName("Crumb")
            b.setText(label)
            b.setAutoRaise(True)
            last = i == len(segs) - 1
            f = b.font()
            f.setBold(last)
            b.setFont(f)
            if icon:
                if icon == "user-home":
                    ic = folder_icon("folder-home")
                else:
                    ic = QIcon.fromTheme(icon)
                    if ic.isNull():
                        ic = theme.icon("orizon-trash" if icon == "user-trash" else "of-drive")
                b.setIcon(ic)
                b.setIconSize(QSize(18, 18))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setStyleSheet("QToolButton{padding:5px 8px;}")
            b.clicked.connect(lambda _c=False, pp=p: self.navigate.emit(pp))
            self._lay.addWidget(b)
            self._items.append((sep, b, p))
        self._lay.addStretch(1)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        if not self._items:
            return
        avail = self.width() - 16
        for sep, b, _p in self._items:
            b.show()
            if sep:
                sep.show()
        if self._more is not None:
            self._more.deleteLater()
            self._more = None
        widths = [(s.sizeHint().width() if s else 0) + b.sizeHint().width() for s, b, _p in self._items]
        total = sum(widths)
        hidden = 0
        while total > avail and hidden < len(self._items) - 1:
            s, b, _p = self._items[hidden]
            b.hide()
            if s:
                s.hide()
            total -= widths[hidden]
            hidden += 1
        if hidden:
            theme = self._theme
            more = QToolButton(self)
            more.setIcon(theme.icon("of-ellipsis", theme.muted))
            more.setAutoRaise(True)
            more.setStyleSheet("QToolButton{padding:6px 6px;}")
            hid = self._items[:hidden]
            more.clicked.connect(lambda _c=False, h=hid, mb=more: self._pop_hidden(h, mb))
            self._lay.insertWidget(0, more)
            self._more = more

    def _pop_hidden(self, hid, btn):
        m = make_menu(self)
        for _s, b, p in hid:
            m.addAction(b.text(), lambda pp=p: self.navigate.emit(pp))
        m.exec_(btn.mapToGlobal(QPoint(0, btn.height())))

    def _pop(self, folder, btn):
        if folder == util.TRASH_URI:
            return
        m = make_menu(self)
        try:
            names = sorted((e.name for e in os.scandir(folder) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")),
                           key=str.lower)
        except OSError:
            names = []
        for n in names[:300]:
            m.addAction(self._theme.icon("of-folder"), n, lambda nn=n: self.navigate.emit(os.path.join(folder, nn)))
        if not names:
            a = m.addAction(_("This folder is empty"))
            a.setEnabled(False)
        m.exec_(btn.mapToGlobal(QPoint(0, btn.height())))


# ---------------------------------------------------------------- sidebar
ROLE_PATH = Qt.UserRole + 1
ROLE_KIND = Qt.UserRole + 2      # header | place | drive | pinned | mountme
ROLE_DEV = Qt.UserRole + 3
ROLE_USAGE = Qt.UserRole + 4     # (used fraction, "X free of Y") for drives
PLACE_MIME = "application/x-orizon-files-place"    # a Quick access entry dragged to a new position


class SidebarDelegate(QStyledItemDelegate):
    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme

    def sizeHint(self, opt, idx):
        kind = idx.data(ROLE_KIND)
        if kind == "header":
            return QSize(200, 36)
        if idx.data(ROLE_USAGE):
            return QSize(200, 50)
        return QSize(200, 34)

    def paint(self, p, opt, idx):
        kind = idx.data(ROLE_KIND)
        r = opt.rect
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        t = self.theme
        if kind == "header":
            f = QFont(opt.font)
            f.setPointSizeF(max(7.5, f.pointSizeF() * 0.88))
            f.setBold(True)
            p.setFont(f)
            p.setPen(t.muted)
            p.drawText(QRect(r.x() + 16, r.y() + 10, r.width() - 24, r.height() - 10), Qt.AlignLeft | Qt.AlignVCenter,
                       str(idx.data(Qt.DisplayRole)).upper())
            p.restore()
            return
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        pill = QRectF(r.x() + 6, r.y() + 1, r.width() - 12, r.height() - 2)
        if selected or hover:
            c = QColor(t.accent)
            if selected:
                c.setAlpha(72 if t.dark else 56)
            else:
                c = QColor(255, 255, 255, 16) if t.dark else QColor(0, 0, 0, 13)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(pill, 6, 6)
        if selected:                                           # Win11: a thin accent bar at the left edge
            p.setBrush(t.accent)
            p.drawRoundedRect(QRectF(r.x() + 6, r.y() + r.height() / 2 - 8, 3, 16), 1.5, 1.5)
        icon = idx.data(Qt.DecorationRole)
        usage = idx.data(ROLE_USAGE)
        top = r.y() + (0 if not usage else 5)
        h = 32 if not usage else 24
        if isinstance(icon, QIcon) and not icon.isNull():
            pm = icon_pixmap(icon, 20, opt.widget)
            dpr = pm.devicePixelRatio() or 1.0
            p.drawPixmap(QRectF(r.x() + 18, top + (h - pm.height() / dpr) / 2 + (1 if not usage else 0), pm.width() / dpr, pm.height() / dpr),
                         pm, QRectF(0, 0, pm.width(), pm.height()))
        p.setPen(t.text)
        p.setFont(opt.font)
        fm = QFontMetrics(opt.font)
        tr = QRect(r.x() + 50, top, r.width() - 62, h)
        p.drawText(tr, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(str(idx.data(Qt.DisplayRole)), Qt.ElideRight, tr.width()))
        if usage:
            frac, label = usage
            bar = QRectF(r.x() + 50, r.y() + 29, r.width() - 66, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 30) if t.dark else QColor(0, 0, 0, 25))
            p.drawRoundedRect(bar, 2, 2)
            fill = QColor(t.c["danger"] if frac > 0.9 else t.accent)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(4.0, bar.width() * frac), bar.height()), 2, 2)
            f = QFont(opt.font)
            f.setPointSizeF(max(7.5, f.pointSizeF() * 0.85))
            p.setFont(f)
            p.setPen(t.muted)
            p.drawText(QRect(r.x() + 50, r.y() + 33, r.width() - 62, 15), Qt.AlignLeft | Qt.AlignVCenter, label)
        p.restore()


class Sidebar(QTreeWidget):
    navigate = pyqtSignal(str)
    contextRequested = pyqtSignal(object, QPoint)
    dropRequested = pyqtSignal(list, str, bool)
    pinRequested = pyqtSignal(list)          # folders dropped on the "Quick access" header or on empty space
    orderChanged = pyqtSignal(list)          # Quick access entries were reordered: the keys (paths) in the new order

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.theme = theme
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setItemDelegate(SidebarDelegate(theme, self))
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.itemClicked.connect(self._clicked)
        self.itemActivated.connect(self._clicked)
        self.customContextMenuRequested.connect(self._ctx)
        self.current_path = ""
        self._press = None
        self._drop_y, self._drop_idx = -1, 0

    def _icon(self, names, glyph):
        for n in names.split("|"):
            ic = QIcon.fromTheme(n)
            if not ic.isNull():
                return ic
        return self.theme.icon(glyph)

    def _add(self, text, path, kind, icon, dev="", usage=None, tip=""):
        it = QTreeWidgetItem(self)
        it.setText(0, text)
        it.setData(0, ROLE_PATH, path)
        it.setData(0, ROLE_KIND, kind)
        it.setData(0, ROLE_DEV, dev)
        if usage:
            it.setData(0, ROLE_USAGE, usage)
        if icon is not None:
            it.setIcon(0, icon)
        if tip:
            it.setToolTip(0, tip)
        if kind == "header":
            it.setFlags(Qt.ItemIsEnabled)
        return it

    def rebuild(self, cfg):
        """Fill the sidebar: Quick access (standard folders the user did not unpin, pinned folders, Trash) and Devices."""
        hidden = set(cfg["hidden_places"])
        self.blockSignals(True)
        self.clear()
        self._add(_("Quick access"), "", "header", None)
        kinds = util.special_folder_icons()
        entries = []                                           # (key, label, kind, icon, tip)
        for _key, label, path, kind in util.standard_places():
            if path not in hidden:
                entries.append((path, label, "place", folder_icon(kind), path))
        for p in cfg["pinned"]:
            if os.path.isdir(p):
                entries.append((p, os.path.basename(p.rstrip("/")) or p, "pinned",
                                folder_icon(kinds.get(os.path.normpath(p), "folder")), p))
        if util.COMPUTER_URI not in hidden:
            entries.append((util.COMPUTER_URI, _("This PC"), "place", self._icon("computer|computer-laptop", "of-drive"), ""))
        if util.TRASH_URI not in hidden:
            entries.append((util.TRASH_URI, _("Trash"), "place",
                            self._icon("user-trash-full|user-trash" if util.trash_count() else "user-trash", "orizon-trash"), ""))
        order = list(cfg["order"])
        entries.sort(key=lambda en: order.index(en[0]) if en[0] in order else len(order))   # stable: new ones keep their place
        for key, label, kind, icon, tip in entries:
            self._add(label, key, kind, icon, tip=tip)
        self._add(_("Devices"), "", "header", None)
        for name, path, dev, total, free in util.volumes():
            frac = 0.0 if not total else (total - free) / float(total)
            label = _("Free: {free} of {total}").format(free=util.human_size(free), total=util.human_size(total))
            ic = self._icon("drive-harddisk" if path == "/" else "drive-removable-media|drive-harddisk", "of-drive")
            self._add(name, path, "drive", ic, dev=dev, usage=(frac, label), tip=path)
        for label, dev in util.unmounted_partitions():
            self._add(label, "", "mountme", self._icon("drive-removable-media|drive-harddisk", "of-drive"), dev=dev,
                      tip=dev)
        self.blockSignals(False)
        self.set_current(self.current_path)

    def set_current(self, path):
        self.current_path = path
        self.blockSignals(True)
        self.clearSelection()
        for i in range(self.topLevelItemCount()):
            it = self.topLevelItem(i)
            if it.data(0, ROLE_KIND) != "header" and it.data(0, ROLE_PATH) == path and path:
                it.setSelected(True)
                self.setCurrentItem(it)
                break
        self.blockSignals(False)
        self.viewport().update()

    def _clicked(self, item, _col=0):
        kind = item.data(0, ROLE_KIND)
        if kind == "header":
            return
        if kind == "mountme":
            self.navigate.emit("mount:" + item.data(0, ROLE_DEV))
            return
        path = item.data(0, ROLE_PATH)
        if path:
            self.navigate.emit(path)

    def _ctx(self, pos):
        it = self.itemAt(pos)
        self.contextRequested.emit(it, self.viewport().mapToGlobal(pos))

    # ---- drops: onto a place/drive/pinned folder (or onto the Trash)
    def _item_target(self, pos):
        it = self.itemAt(pos)
        if not it or it.data(0, ROLE_KIND) in ("header", "mountme") or it.data(0, ROLE_PATH) == util.COMPUTER_URI:
            return None
        return it.data(0, ROLE_PATH)

    # ---- reordering Quick access by dragging its entries
    def quick_keys(self):
        return [it.data(0, ROLE_PATH) for it in self._quick_items()]

    def _quick_items(self):
        items = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        return [it for it in items if it.data(0, ROLE_KIND) in ("place", "pinned")]

    def mousePressEvent(self, e):
        self._press = (e.pos(), self.itemAt(e.pos())) if e.button() == Qt.LeftButton else None
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and (e.buttons() & Qt.LeftButton):
            from PyQt5.QtWidgets import QApplication
            pos, it = self._press
            if it is not None and it.data(0, ROLE_KIND) in ("place", "pinned") \
                    and (e.pos() - pos).manhattanLength() >= QApplication.startDragDistance():
                self._press = None
                self._drag_entry(it)
                return
        super().mouseMoveEvent(e)

    def _drag_entry(self, it):
        mime = QMimeData()
        mime.setData(PLACE_MIME, str(it.data(0, ROLE_PATH)).encode("utf-8"))
        d = QDrag(self)
        d.setMimeData(mime)
        r = self.visualItemRect(it)
        d.setPixmap(self.viewport().grab(r))
        d.setHotSpot(QPoint(r.width() // 2, r.height() // 2))
        d.exec_(Qt.MoveAction)
        self._drop_y = -1
        self.viewport().update()

    def _slot(self, pos):
        """(index among the Quick access entries to insert before, y of the indicator line) for a drop at pos."""
        items = self._quick_items()
        for k, it in enumerate(items):
            r = self.visualItemRect(it)
            if pos.y() < r.center().y():
                return k, r.top()
        if items:
            return len(items), self.visualItemRect(items[-1]).bottom()
        return 0, -1

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._drop_y >= 0:
            p = QPainter(self.viewport())
            p.setPen(QPen(self.theme.accent, 2))
            p.drawLine(12, self._drop_y, self.viewport().width() - 12, self._drop_y)
            p.end()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(PLACE_MIME) or e.mimeData().hasUrls():
            e.accept()

    def _pin_dirs(self, e):
        """Folders of a drop that lands on the "Quick access" header or on empty space (those get pinned)."""
        it = self.itemAt(e.pos())
        if it is not None and self.indexOfTopLevelItem(it) != 0:
            return []
        return [u for u in drop_urls(e.mimeData()) if os.path.isdir(u)]

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(PLACE_MIME):
            self._drop_idx, self._drop_y = self._slot(e.pos())
            self.viewport().update()
            e.setDropAction(Qt.MoveAction)
            e.accept()
            return
        t = self._item_target(e.pos())
        if t:
            it = self.itemAt(e.pos())
            self.setCurrentItem(it)
            e.accept()
        elif self._pin_dirs(e):
            e.accept()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._drop_y = -1
        self.set_current(self.current_path)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasFormat(PLACE_MIME):
            key = bytes(e.mimeData().data(PLACE_MIME)).decode("utf-8")
            keys = self.quick_keys()
            idx, self._drop_y = self._slot(e.pos())[0], -1
            if key in keys:
                old = keys.index(key)
                keys.remove(key)
                keys.insert(idx - 1 if old < idx else idx, key)
                self.orderChanged.emit(keys)
            e.setDropAction(Qt.MoveAction)
            e.accept()
            self.viewport().update()
            return
        t = self._item_target(e.pos())
        urls = drop_urls(e.mimeData())
        pins = [] if t else self._pin_dirs(e)
        self.set_current(self.current_path)
        if t and urls:
            move = True if t == util.TRASH_URI else drop_is_move(e, urls, t)
            self.dropRequested.emit(urls, t, move)
        elif pins:
            self.pinRequested.emit(pins)
        e.setDropAction(Qt.CopyAction)
        e.accept()


# ---------------------------------------------------------------- title bar pieces
class DragArea(QWidget):
    """Empty part of the title strip: drag to move the window, double-click to maximize/restore."""
    doubleClicked = pyqtSignal()
    tabDropped = pyqtSignal(str)            # a tab dragged here from another window

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        from .tabs import TAB_MIME
        if e.mimeData().hasFormat(TAB_MIME):
            e.setDropAction(Qt.MoveAction)
            e.accept()
        else:
            e.ignore()

    def dropEvent(self, e):
        from .tabs import TAB_MIME, TabStrip
        src = TabStrip._source
        if not e.mimeData().hasFormat(TAB_MIME):
            e.ignore()
            return
        if src is not None and src.window() is self.window():
            e.setDropAction(Qt.CopyAction)   # a tab of this very window: nothing to do, and it must not be detached
            e.accept()
            return
        e.setDropAction(Qt.MoveAction)
        e.accept()
        self.tabDropped.emit(bytes(e.mimeData().data(TAB_MIME)).decode("utf-8"))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.window().windowHandle()
            if h is not None:
                h.startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.doubleClicked.emit()


def caption_button(theme, glyph, tip, name="Caption"):
    b = QToolButton()
    b.setObjectName(name)
    b.setIcon(theme.icon(glyph))
    b.setIconSize(QSize(16, 16))          # the glyphs are drawn on a 16 px grid: 1:1 keeps their lines sharp
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.NoFocus)
    return b


# ---------------------------------------------------------------- details pane
class DetailsPane(QFrame):
    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.setObjectName("DetailsPane")
        self.theme = theme
        self.setMinimumWidth(250)
        self.setMaximumWidth(330)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 20, 16, 16)
        lay.setSpacing(10)
        self.pic = QLabel(self)
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumHeight(132)
        lay.addWidget(self.pic)
        self.name = QLabel(self)
        self.name.setObjectName("dpName")
        self.name.setWordWrap(True)
        self.name.setAlignment(Qt.AlignHCenter)
        self.name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.name)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(8)
        lay.addLayout(self.grid)
        lay.addStretch(1)
        self.hint = QLabel(_("Select a file to see its details"), self)
        self.hint.setObjectName("Empty")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.hint)
        self.update_for([])

    def _row(self, r, key, val):
        k = QLabel(key, self)
        k.setObjectName("dpKey")
        k.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        v = QLabel(val, self)
        v.setWordWrap(True)
        v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.grid.addWidget(k, r, 0)
        self.grid.addWidget(v, r, 1)

    def update_for(self, paths, icon_for=None):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().setParent(None)
                it.widget().deleteLater()
        self.hint.setVisible(not paths)
        self.pic.setVisible(bool(paths))
        self.name.setVisible(bool(paths))
        if not paths:
            return
        if len(paths) > 1:
            self.pic.setPixmap(self.theme.icon("of-file").pixmap(QSize(64, 64)))
            self.name.setText(_("{n} items selected").format(n=len(paths)))
            total = 0
            for p in paths:
                try:
                    if os.path.isfile(p):
                        total += os.path.getsize(p)
                except OSError:
                    pass
            self._row(0, _("Size"), util.human_size(total))
            return
        p = paths[0]
        self.name.setText(os.path.basename(p.rstrip("/")) or p)
        pm = QPixmap()
        ext = os.path.splitext(p)[1].lower()
        from .fsmodel import IMAGE_EXT
        if ext in IMAGE_EXT and os.path.isfile(p):
            pm = QPixmap(p)
            if not pm.isNull():
                pm = pm.scaled(200, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if pm.isNull():
            ic = icon_for(p) if icon_for else QIcon()
            pm = ic.pixmap(QSize(96, 96)) if isinstance(ic, QIcon) and not ic.isNull() else QPixmap()
        self.pic.setPixmap(pm)
        try:
            st = os.lstat(p)
        except OSError:
            return
        mt = util.mime_of(p)
        kind = _("Folder") if os.path.isdir(p) and not os.path.islink(p) else (mt.comment() or mt.name())
        r = 0
        self._row(r, _("Type"), kind)
        r += 1
        if not os.path.isdir(p):
            self._row(r, _("Size"), "%s (%s)" % (util.human_size(st.st_size), QLocale.system().toString(st.st_size)))
            r += 1
        self._row(r, _("Modified"), QLocale.system().toString(QDateTime.fromSecsSinceEpoch(int(st.st_mtime)), QLocale.ShortFormat))
        r += 1
        self._row(r, _("Location"), os.path.dirname(p))
