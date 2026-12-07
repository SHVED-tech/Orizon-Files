"""One tab: model + views + history + selection/clipboard/new-item/search logic."""
import os
import time

from PyQt5.QtCore import (QByteArray, QFileInfo, QLocale, QMimeData, QModelIndex, QPoint, QSize, Qt, QThread, QTimer,
                          QUrl, pyqtSignal)
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QFileIconProvider, QHeaderView, QLabel, QStackedWidget,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import util
from .computer import ComputerView
from .fsmodel import FsModel, IsDirRole, PathRole, SortProxy, TrashNameRole
from .i18n import _, plural_items
from .theme import folder_icon
from .widgets import FileDetailsView, FileIconView

SIZES = {"xl": 144, "l": 96, "m": 64, "s": 40}


class SearchThread(QThread):
    found = pyqtSignal(list)
    finishedSearch = pyqtSignal(bool)        # True when the result limit was hit

    def __init__(self, root, query, hidden, parent=None):
        super().__init__(parent)
        self.root, self.q, self.hidden = root, query.lower(), hidden
        self.stop = False

    def run(self):
        batch, total, visited = [], 0, 0
        for root, dirs, files in os.walk(self.root, followlinks=False):
            if self.stop:
                return
            visited += 1
            if not self.hidden:
                dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name, is_dir in [(d, True) for d in dirs] + [(f, False) for f in files]:
                if not self.hidden and name.startswith("."):
                    continue
                if self.q in name.lower():
                    p = os.path.join(root, name)
                    try:
                        st = os.lstat(p)
                        batch.append((p, is_dir, st.st_size, st.st_mtime))
                    except OSError:
                        continue
                    total += 1
            if len(batch) >= 40:
                self.found.emit(batch)
                batch = []
            if total >= 3000 or visited > 200000:
                break
        if batch:
            self.found.emit(batch)
        self.finishedSearch.emit(total >= 3000)


class SearchResults(QTreeWidget):
    openRequested = pyqtSignal()
    contextRequested = pyqtSignal(QPoint)

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(22, 22))
        self.setColumnCount(4)
        self.setHeaderLabels([_("Name"), _("Location"), _("Size"), _("Date modified")])
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSortingEnabled(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.contextRequested)
        self.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.setColumnWidth(0, 300)
        self.setColumnWidth(1, 320)
        self.setColumnWidth(2, 90)
        self._icons = QFileIconProvider()
        self.itemDoubleClicked.connect(lambda *_a: self.openRequested.emit())

    def add(self, rows):
        loc = QLocale.system()
        from PyQt5.QtCore import QDateTime
        self.setSortingEnabled(False)
        for p, is_dir, size, mtime in rows:
            it = QTreeWidgetItem(self)
            it.setText(0, os.path.basename(p))
            it.setText(1, os.path.dirname(p))
            it.setText(2, "" if is_dir else util.human_size(size))
            it.setText(3, loc.toString(QDateTime.fromSecsSinceEpoch(int(mtime)), QLocale.ShortFormat))
            it.setData(0, Qt.UserRole, p)
            it.setIcon(0, folder_icon() if is_dir else self._icons.icon(QFileInfo(p)))
        self.setSortingEnabled(True)

    def paths(self):
        return [i.data(0, Qt.UserRole) for i in self.selectedItems()]

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.openRequested.emit()
            return
        super().keyPressEvent(e)


class FilePane(QWidget):
    locationChanged = pyqtSignal(str)
    selectionChanged = pyqtSignal()
    statusMessage = pyqtSignal(str)
    openTab = pyqtSignal(str)
    openWindow = pyqtSignal(str)
    contextRequested = pyqtSignal(QPoint)
    dropRequested = pyqtSignal(list, str, bool)
    zoomRequested = pyqtSignal(int)
    contentsChanged = pyqtSignal()
    searchStateChanged = pyqtSignal(bool)
    renamed = pyqtSignal(str, str)           # old path, new path
    created = pyqtSignal(str)                # a new folder / file was made
    locationRequested = pyqtSignal(str)      # a tile of This PC was opened (path or 'mount:dev')
    driveContext = pyqtSignal(object, object)

    def __init__(self, cfg, theme, parent=None):
        super().__init__(parent)
        self.cfg, self.theme = cfg, theme
        self.path = ""                       # real folder on disk (Trash/files for the Trash)
        self.trash = False
        self.computer = False                # showing the This PC page
        self.back, self.fwd = [], []
        self.mode = cfg["view"]
        self.searching = False
        self._search_thread = None
        self._search_query = ""
        self._build_models()

        self.icon_view = FileIconView(theme, self)
        self.detail_view = FileDetailsView(theme, self)
        self.results = SearchResults(theme, self)
        self.pages = QStackedWidget(self)
        self.computer_view = ComputerView(theme, self)
        self.computer_view.locationRequested.connect(self.locationRequested)
        self.computer_view.driveContext.connect(self.driveContext)
        for w in (self.icon_view, self.detail_view, self.results, self.computer_view):
            self.pages.addWidget(w)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.pages)
        self.empty = QLabel("", self)
        self.empty.setObjectName("Empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.empty.hide()

        self._attach_models()
        for v in (self.icon_view, self.detail_view):
            v.dropRequested.connect(self.dropRequested)
            v.zoomRequested.connect(self.zoomRequested)
            v.openRequested.connect(self.open_selected)
            v.customContextMenuRequested.connect(lambda pos, vv=v: self._ctx(vv, pos))
            v.itemDelegate().renameFailed.connect(self.statusMessage) if hasattr(v.itemDelegate(), "renameFailed") else None
        self.detail_view.rename_delegate.renameFailed.connect(self.statusMessage)
        self.detail_view.rename_delegate.renamed.connect(self.renamed)
        self.icon_view.itemDelegate().renamed.connect(self.renamed)
        self.results.openRequested.connect(self._open_result)
        self.results.contextRequested.connect(lambda pos: self.contextRequested.emit(self.results.viewport().mapToGlobal(pos)))
        self.results.itemSelectionChanged.connect(self.selectionChanged)
        self.set_view(self.mode, cfg["icon_size"])

    # ------------------------------------------------------------ models
    def _build_models(self):
        self.model = FsModel(self)
        self.model.thumbs_enabled = self.cfg["thumbnails"]
        self.model.set_filter_hidden(self.cfg["show_hidden"])
        self.proxy = SortProxy(self)
        self.proxy.setSourceModel(self.model)
        self.model.directoryLoaded.connect(self._update_empty)
        for sig in (self.proxy.rowsInserted, self.proxy.rowsRemoved, self.proxy.layoutChanged, self.proxy.modelReset):
            sig.connect(self._rows_changed)

    def _attach_models(self):
        self.icon_view.setModel(self.proxy)
        self.detail_view.setModel(self.proxy)
        self.detail_view.setSelectionModel(self.icon_view.selectionModel())
        self.detail_view.setup_header()
        self.sel = self.icon_view.selectionModel()
        self.sel.selectionChanged.connect(lambda *_a: self.selectionChanged.emit())
        self.proxy.sort(self.cfg["sort_column"], Qt.DescendingOrder if self.cfg["sort_desc"] else Qt.AscendingOrder)
        self.detail_view.header().setSortIndicator(self.cfg["sort_column"],
                                                   Qt.DescendingOrder if self.cfg["sort_desc"] else Qt.AscendingOrder)
        self.detail_view.header().sortIndicatorChanged.connect(self._header_sort)

    def _header_sort(self, col, order):
        self.cfg["sort_column"], self.cfg["sort_desc"] = col, order == Qt.DescendingOrder
        self.contentsChanged.emit()

    def _rows_changed(self, *a):
        QTimer.singleShot(0, self._after_rows)

    def _after_rows(self):
        self._update_empty()
        self.contentsChanged.emit()

    def _update_empty(self, *a):
        if self.searching or not self.path or self.computer:
            self.empty.hide()
            return
        root = self.proxy.mapFromSource(self.model.index(self.path))
        n = self.proxy.rowCount(root)
        loaded = not self.model.canFetchMore(self.model.index(self.path))
        if n == 0 and loaded:
            self.empty.setText(_("The Trash is empty") if self.trash else _("This folder is empty"))
            self.empty.setGeometry(self.rect())
            self.empty.show()
            self.empty.raise_()
        else:
            self.empty.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.empty.setGeometry(self.rect())

    def refresh(self):
        """Rebuild the model: picks up changes on file systems without change notifications."""
        keep = self.token()
        hv = self.view().verticalScrollBar().value()
        old_model, old_proxy = self.model, self.proxy
        self._build_models()
        self._attach_models()
        old_proxy.deleteLater()
        old_model.deleteLater()
        self.path = ""
        self.go(keep, push=False)
        QTimer.singleShot(150, lambda: self.view().verticalScrollBar().setValue(hv))

    # ------------------------------------------------------------ views
    def view(self):
        if self.computer:
            return self.computer_view
        return self.detail_view if self.mode == "details" else self.icon_view

    def set_view(self, mode, size=None):
        self.mode = mode
        if size:
            self.cfg["icon_size"] = size
        if mode == "details":
            self.pages.setCurrentWidget(self.detail_view)
        else:
            self.icon_view.set_mode("list" if mode == "list" else "icons", self.cfg["icon_size"])
            self.pages.setCurrentWidget(self.icon_view)
        if self.searching:
            self.pages.setCurrentWidget(self.results)
        elif self.computer:
            self.pages.setCurrentWidget(self.computer_view)

    def set_zoom(self, size):
        self.cfg["icon_size"] = size
        if self.mode == "icons":
            self.icon_view.set_mode("icons", size)

    def sort_by(self, col, desc):
        order = Qt.DescendingOrder if desc else Qt.AscendingOrder
        self.proxy.sort(col, order)
        h = self.detail_view.header()
        h.blockSignals(True)
        h.setSortIndicator(col, order)
        h.blockSignals(False)
        self.cfg["sort_column"], self.cfg["sort_desc"] = col, desc

    def apply_hidden(self):
        self.model.set_filter_hidden(self.cfg["show_hidden"])

    def apply_thumbs(self):
        self.model.thumbs_enabled = self.cfg["thumbnails"]
        self.model.clear_thumbs()
        self.view().viewport().update()

    # ------------------------------------------------------------ navigation
    def token(self):
        if self.computer:
            return util.COMPUTER_URI
        return util.TRASH_URI if self.trash else self.path

    def go(self, location, push=True):
        if location == util.COMPUTER_URI:
            return self._go_computer(push)
        trash = location == util.TRASH_URI
        if trash:
            util.ensure_trash()
            real = util.trash_files_dir()
        else:
            real = os.path.normpath(location)
        if not os.path.exists(real):
            self.statusMessage.emit(_("“{path}” does not exist.").format(path=location))
            return False
        if not os.path.isdir(real):
            return False
        if not os.access(real, os.R_OK | os.X_OK):
            self.statusMessage.emit(_("You do not have access to “{path}”.").format(path=real))
            return False
        if push and self.path:
            self.back.append(self.token())
            self.fwd.clear()
        self.exit_search(refresh=False)
        if self.computer:
            self.computer = False
            self.set_view(self.mode)
        self.path, self.trash = real, trash
        self.model.is_trash = trash
        self.model._trash_cache.clear()
        for v in (self.icon_view, self.detail_view):
            v.drop_enabled = not trash
            v.root_path = real
        self.proxy.root_path = real
        self.proxy.set_pattern("")
        self.model.setRootPath(real)
        idx = self.proxy.mapFromSource(self.model.index(real))
        self.icon_view.setRootIndex(idx)
        self.detail_view.setRootIndex(idx)
        self.sel.clearSelection()
        self.icon_view.verticalScrollBar().setValue(0)
        self.detail_view.verticalScrollBar().setValue(0)
        self._update_empty()
        self.locationChanged.emit(self.token())
        self.selectionChanged.emit()
        return True

    def _go_computer(self, push):
        if not self.path:                    # a first page: give the models a real folder to rest on
            self.go(os.path.expanduser("~"), push=False)
        if self.computer:
            self.computer_view.refresh()
            return True
        if push:
            self.back.append(self.token())
            self.fwd.clear()
        self.exit_search(refresh=False)
        self.computer = True
        self.computer_view.refresh()
        self.pages.setCurrentWidget(self.computer_view)
        self.empty.hide()
        self.sel.clearSelection()
        self.locationChanged.emit(util.COMPUTER_URI)
        self.selectionChanged.emit()
        return True

    def go_back(self):
        if self.back:
            cur = self.token()
            tok = self.back.pop()
            if self.go(tok, push=False):
                self.fwd.append(cur)

    def go_forward(self):
        if self.fwd:
            cur = self.token()
            tok = self.fwd.pop()
            if self.go(tok, push=False):
                self.back.append(cur)

    def go_up(self):
        if self.computer or self.trash or util.is_trash_path(self.path):
            return
        parent = os.path.dirname(self.path.rstrip("/")) or "/"
        if parent != self.path:
            self.go(parent)

    def can_up(self):
        return not self.computer and not self.trash and self.path not in ("", "/")

    # ------------------------------------------------------------ selection
    def selected_paths(self):
        if self.computer:
            return []
        if self.searching:
            return self.results.paths()
        out = []
        for i in self.sel.selectedIndexes():
            if i.column() == 0:
                out.append(i.data(PathRole))
        return out

    def selected_names(self):
        """Display names (original names in the Trash)."""
        return [i.data(Qt.DisplayRole) for i in self.sel.selectedIndexes() if i.column() == 0]

    def select_all(self):
        if self.computer:
            return
        if self.searching:
            self.results.selectAll()
        else:
            self.view().selectAll()

    def select_none(self):
        if self.searching:
            self.results.clearSelection()
        else:
            self.sel.clearSelection()

    def invert_selection(self):
        if self.computer or self.searching:
            return
        root = self.view().rootIndex()
        from PyQt5.QtCore import QItemSelection, QItemSelectionModel
        cur = set(i.row() for i in self.sel.selectedIndexes() if i.column() == 0)
        new = QItemSelection()
        for r in range(self.proxy.rowCount(root)):
            if r not in cur:
                i = self.proxy.index(r, 0, root)
                new.select(i, self.proxy.index(r, self.proxy.columnCount() - 1, root) if self.mode == "details" else i)
        self.sel.select(new, QItemSelectionModel.ClearAndSelect)

    def select_paths(self, paths, edit=False, _tries=0):
        from PyQt5.QtCore import QItemSelection, QItemSelectionModel
        if self.searching:
            return
        want = [os.path.normpath(p) for p in paths if os.path.dirname(os.path.normpath(p)) == self.path]
        if not want:
            return
        found = QItemSelection()
        first = None
        for p in want:
            si = self.model.index(p)
            pi = self.proxy.mapFromSource(si) if si.isValid() else QModelIndex()
            if pi.isValid():
                found.select(pi, pi)
                first = first or pi
        if first is None:
            if _tries < 30:
                QTimer.singleShot(60, lambda: self.select_paths(paths, edit, _tries + 1))
            return
        self.sel.select(found, QItemSelectionModel.ClearAndSelect)
        self.view().scrollTo(first, QAbstractItemView.PositionAtCenter)
        self.view().setCurrentIndex(first)
        if edit:
            self.view().edit(first)

    # ------------------------------------------------------------ opening
    def open_selected(self):
        paths = self.selected_paths()
        if not paths:
            return
        dirs = [p for p in paths if os.path.isdir(p)]
        files = [p for p in paths if not os.path.isdir(p)]
        if len(dirs) == 1 and not files and not self.searching:
            self.go(dirs[0])
        elif dirs and not files and self.searching:
            self.go(dirs[0])
        else:
            for d in dirs:
                self.openTab.emit(d)
        for f in files:
            self.open_file(f)

    def open_file(self, f):
        """Open one file with its default application; .desktop links (Trash, folders, web) are followed in the app."""
        if f.lower().endswith(".desktop"):
            kind, val = util.desktop_target(f)
            done = False
            if kind == "trash":
                done = self.go(util.TRASH_URI)
            elif kind == "dir":
                done = self.go(val)
            elif kind in ("file", "url"):
                done = util.open_with_default(val)
            elif kind == "app" and util.is_trusted_launcher(f):
                done = util.launch_desktop_app(f)
            if done:
                return True
        if not util.open_with_default(f):
            self.statusMessage.emit(_("Could not open “{name}”").format(name=os.path.basename(f)))
            return False
        return True

    def _open_result(self):
        paths = self.results.paths()
        if len(paths) == 1 and os.path.isdir(paths[0]):
            self.go(paths[0])
        else:
            for f in paths:
                if os.path.isdir(f):
                    self.openTab.emit(f)
                else:
                    self.open_file(f)

    def _ctx(self, view, pos):
        idx = view.indexAt(pos)
        if idx.isValid():
            if not self.sel.isSelected(idx.sibling(idx.row(), 0)):
                from PyQt5.QtCore import QItemSelectionModel
                self.sel.select(idx, QItemSelectionModel.ClearAndSelect | (QItemSelectionModel.Rows if self.mode == "details" else QItemSelectionModel.NoUpdate))
        else:
            self.sel.clearSelection()
        self.contextRequested.emit(view.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ clipboard
    def clipboard_set(self, cut):
        paths = self.selected_paths()
        if not paths or self.trash and not cut:
            if not paths:
                return
        mime = QMimeData()
        urls = [QUrl.fromLocalFile(p) for p in paths]
        mime.setUrls(urls)
        mime.setText("\n".join(paths))
        action = "cut" if cut else "copy"
        data = action + "\n" + "\n".join(u.toEncoded().data().decode() for u in urls)
        mime.setData("x-special/gnome-copied-files", QByteArray(data.encode()))
        if cut:
            mime.setData("application/x-kde-cutselection", QByteArray(b"1"))
        QApplication.clipboard().setMimeData(mime)
        self.model.cut_paths = set(paths) if cut else set()
        self.view().viewport().update()

    @staticmethod
    def clipboard_paths():
        """(paths, is_cut) from the clipboard (GNOME, KDE and plain uri-list conventions)."""
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasUrls():
            return [], False
        paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
        cut = False
        if mime.hasFormat("x-special/gnome-copied-files"):
            cut = bytes(mime.data("x-special/gnome-copied-files")).decode("utf-8", "ignore").startswith("cut")
        elif mime.hasFormat("application/x-kde-cutselection"):
            cut = bytes(mime.data("application/x-kde-cutselection")).strip() == b"1"
        return paths, cut

    def can_paste(self):
        return bool(self.clipboard_paths()[0]) and not self.trash and not self.searching and not self.computer

    # ------------------------------------------------------------ new items / rename
    def new_folder(self):
        if self.trash or self.searching or self.computer:
            return
        path = util.unique_path(os.path.join(self.path, _("New folder")))
        try:
            os.mkdir(path)
        except OSError as e:
            self.statusMessage.emit(_("Could not create “{name}”: {err}").format(name=os.path.basename(path), err=e.strerror or e))
            return
        self.created.emit(path)
        self.select_paths([path], edit=True)

    def new_file(self, name=None, template=None):
        if self.trash or self.searching or self.computer:
            return
        path = util.unique_path(os.path.join(self.path, name or _("New text file")))
        try:
            if template:
                import shutil
                shutil.copyfile(template, path)
            else:
                open(path, "x").close()
        except OSError as e:
            self.statusMessage.emit(_("Could not create “{name}”: {err}").format(name=os.path.basename(path), err=e.strerror or e))
            return
        self.created.emit(path)
        self.select_paths([path], edit=True)

    def rename(self):
        if self.trash or self.searching or self.computer:
            return
        idx = [i for i in self.sel.selectedIndexes() if i.column() == 0]
        if len(idx) == 1:
            self.view().edit(idx[0])

    # ------------------------------------------------------------ search
    def start_search(self, query):
        query = query.strip()
        if self.computer:
            return
        if not query:
            self.exit_search()
            return
        self._stop_search_thread()
        self.searching = True
        self._search_query = query
        self.results.clear()
        self.pages.setCurrentWidget(self.results)
        self.empty.hide()
        t = SearchThread(self.path, query, self.cfg["show_hidden"], self)
        t.found.connect(self.results.add)
        t.finishedSearch.connect(self._search_done)
        self._search_thread = t
        t.start()
        self.searchStateChanged.emit(True)
        self.statusMessage.emit(_("Searching…"))

    def _search_done(self, limited):
        n = self.results.topLevelItemCount()
        self.statusMessage.emit(plural_items(n) if n else _("No results"))
        self.contentsChanged.emit()

    def _stop_search_thread(self):
        if self._search_thread is not None:
            self._search_thread.stop = True
            self._search_thread.wait(800)
            self._search_thread = None

    def exit_search(self, refresh=True):
        if not self.searching:
            return
        self._stop_search_thread()
        self.searching = False
        self.results.clear()
        self.set_view(self.mode)
        self.searchStateChanged.emit(False)
        if refresh:
            self._update_empty()

    def filter_names(self, text):
        if self.searching:
            return
        self.proxy.set_pattern(text)

    # ------------------------------------------------------------ misc
    def item_count(self):
        if self.computer:
            return self.computer_view.count()
        if self.searching:
            return self.results.topLevelItemCount()
        root = self.proxy.mapFromSource(self.model.index(self.path)) if self.path else QModelIndex()
        return self.proxy.rowCount(root)

    def icon_for(self, path):
        if os.path.isdir(path):
            return self.model._special.get(os.path.normpath(path), folder_icon())
        return QFileIconProvider().icon(QFileInfo(path))

    def shutdown(self):
        self._stop_search_thread()
