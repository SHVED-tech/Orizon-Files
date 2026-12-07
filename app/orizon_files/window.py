"""The main window: Windows 11 style title strip with tabs, address + search row, command bar, sidebar, status bar."""
import os
import shutil

from PyQt5.QtCore import QEvent, QPoint, QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QIcon, QKeySequence, QPainter
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                             QSizePolicy, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import branding, util
from .dialogs import (AppChooser, ConflictDialog, DiskPropertiesDialog, ProgressDialog, PropertiesDialog, confirm, info_box)
from .fileops import OpWorker
from .i18n import _, plural_items
from .pane import FilePane
from .settings import VERSION, SettingsPage
from .tabs import TabStrip
from .theme import folder_icon, make_menu
from .widgets import AddressBar, DetailsPane, DragArea, Sidebar, caption_button

SHADOW = 9
ZOOM_STEPS = [32, 40, 48, 64, 80, 96, 128, 160]


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


class MainWindow(QWidget):
    def __init__(self, cfg, theme, csd=True):
        flags = Qt.Window | (Qt.FramelessWindowHint if csd else Qt.Widget)
        super().__init__(None, flags)
        self.cfg, self.theme, self.csd = cfg, theme, csd
        self.tabs = []                      # one widget per tab: a FilePane or the SettingsPage
        self._last_pane = None              # the file tab that was active last (commands act on it)
        self._settings = None
        self._max = "false"
        self._ops = set()
        self._undo, self._redo = [], []      # (label, undo steps, redo steps)
        self.partner = None                 # the file tab shown beside the current one (split view)
        self._right_active = False          # the keyboard focus is in the split view's right pane
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._clear_flash)
        self._tmp_status = ""
        self.setWindowTitle(_("Files"))
        self.setWindowIcon(self._app_icon())
        self.setMinimumSize(760, 480)
        self.resize(cfg["width"], cfg["height"])
        self.setMouseTracking(True)
        if csd:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._margin = SHADOW if csd else 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self._margin, self._margin, self._margin, self._margin)
        outer.setSpacing(0)
        self.shell = QFrame(self)
        self.shell.setObjectName("Shell")
        self.shell.setMouseTracking(True)
        # The resize cursors are set on this window for its transparent border only. A child without a cursor of its
        # own inherits the window's one, so the shell gets an explicit arrow: nothing inside can show a stale resize cursor.
        self.shell.setCursor(Qt.ArrowCursor)
        outer.addWidget(self.shell)
        sl = QVBoxLayout(self.shell)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sl.addWidget(self._build_title_strip())
        self.mainstack = QStackedWidget()
        self.files_page = QWidget()
        fl = QVBoxLayout(self.files_page)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        fl.addWidget(self._build_bar())
        fl.addWidget(self._build_body(), 1)
        fl.addWidget(self._build_status())
        self.mainstack.addWidget(self.files_page)
        sl.addWidget(self.mainstack, 1)
        self._build_actions()
        self._set_max_prop(False)
        self._rebuild_sidebar()
        self._vol_ticks = 0
        self._vol_sig = None
        self._vol_timer = QTimer(self)
        self._vol_timer.timeout.connect(self._poll_volumes)
        self._vol_timer.start(4000)
        self.details.setVisible(cfg["details_pane"])
        self._sync_view_buttons()

    # ================================================================== construction
    def _app_icon(self):
        return branding.app_icon(self.cfg)

    def _rebuild_sidebar(self):
        self.sidebar.rebuild(self.cfg)
        for p in self.panes:
            if p.computer:
                p.computer_view.refresh()

    def _tool(self, glyph, tip, slot=None, name="Cmd", text=None, color=None):
        b = QToolButton()
        b.setObjectName(name)
        b.setIcon(self.theme.icon(glyph, color))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.NoFocus)
        if text:
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setProperty("labeled", "true")
        if slot:
            b.clicked.connect(lambda _c=False: slot())
        return b

    def _vline(self):
        f = QFrame()
        f.setObjectName("VLine")
        f.setFixedHeight(20)
        return f

    def _build_title_strip(self):
        strip = QWidget()
        strip.setObjectName("TitleStrip")
        strip.setFixedHeight(44)
        h = QHBoxLayout(strip)
        h.setContentsMargins(12, 0, 0, 0)
        h.setSpacing(4)
        self.logo_lbl = QLabel()
        self.logo_lbl.setPixmap(self._app_icon().pixmap(QSize(20, 20)))
        self.logo_lbl.setContentsMargins(0, 6, 8, 0)
        h.addWidget(self.logo_lbl)
        self.tabbar = TabStrip(self.theme, self._tab_payload)
        self.tabbar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.tabbar.currentChanged.connect(self._tab_changed)
        self.tabbar.tabMoved.connect(lambda a, b: self.tabs.insert(b, self.tabs.pop(a)))
        self.tabbar.closeRequested.connect(lambda i: self._safe(self.close_tab, i))
        self.tabbar.contextRequested.connect(self._tab_menu)
        self.tabbar.detachRequested.connect(lambda i: self._safe(self.detach_tab, i))
        self.tabbar.tabDropped.connect(lambda loc: self._safe(self.add_tab, loc))
        h.addWidget(self.tabbar)
        self.newtab_btn = self._tool("list-add", _("New tab") + "  Ctrl+T", lambda: self.add_tab(), name="NewTab")   # opens Home
        self.newtab_btn.setIconSize(QSize(16, 16))
        h.addWidget(self.newtab_btn)
        self.drag = DragArea()
        self.drag.setMinimumWidth(60)
        self.drag.doubleClicked.connect(self.toggle_max)
        self.drag.tabDropped.connect(lambda loc: self._safe(self.add_tab, loc))
        h.addWidget(self.drag, 1)
        if self.csd:
            self.b_min = caption_button(self.theme, "cap-minimize", _("Minimize"))
            self.b_max = caption_button(self.theme, "cap-maximize", _("Maximize"))
            self.b_close = caption_button(self.theme, "cap-close", _("Close"), "CaptionClose")
            self.b_close.setProperty("Caption", True)
            self.b_min.clicked.connect(self.showMinimized)
            self.b_max.clicked.connect(self.toggle_max)
            self.b_close.clicked.connect(self.close)
            for b in (self.b_min, self.b_max, self.b_close):
                b.setStyleSheet("QToolButton{border-radius:0;padding:0;min-width:46px;max-width:46px;min-height:34px;max-height:34px;}"
                                + ("QToolButton:hover{background:#c42b1c;}" if b is self.b_close else ""))
                h.addWidget(b, 0, Qt.AlignTop)
            h.setAlignment(self.b_min, Qt.AlignTop)
            h.setAlignment(self.b_max, Qt.AlignTop)
            h.setAlignment(self.b_close, Qt.AlignTop)
        return strip

    def _build_bar(self):
        bar = QWidget()
        bar.setObjectName("Bar")
        v = QVBoxLayout(bar)
        v.setContentsMargins(10, 6, 10, 4)
        v.setSpacing(4)
        # ---- navigation row
        nav = QHBoxLayout()
        nav.setSpacing(2)
        self.b_back = self._tool("go-previous", _("Back") + "  Alt+←", lambda: self.pane().go_back(), "Nav")
        self.b_fwd = self._tool("go-next", _("Forward") + "  Alt+→", lambda: self.pane().go_forward(), "Nav")
        self.b_up = self._tool("go-up", _("Up") + "  Alt+↑", lambda: self.pane().go_up(), "Nav")
        self.b_refresh = self._tool("view-refresh", _("Refresh") + "  F5", lambda: self.pane().refresh(), "Nav")
        for b in (self.b_back, self.b_fwd, self.b_up, self.b_refresh):
            nav.addWidget(b)
        self.addr = AddressBar(self.theme)
        self.addr.navigate.connect(self.navigate)
        self.addr.dropRequested.connect(self.transfer)
        nav.addSpacing(6)
        nav.addWidget(self.addr, 1)
        nav.addSpacing(6)
        sbox = QFrame()
        sbox.setObjectName("SearchBox")
        sbox.setFixedWidth(260)
        sh = QHBoxLayout(sbox)
        sh.setContentsMargins(10, 0, 4, 0)
        sh.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search_text)
        self.search.returnPressed.connect(self._search_enter)
        sh.addWidget(self.search, 1)
        mag = QLabel()
        mag.setPixmap(self.theme.icon("of-search", self.theme.muted).pixmap(QSize(16, 16)))
        sh.addWidget(mag)
        self.searchbox = sbox
        nav.addWidget(sbox)
        v.addLayout(nav)
        # ---- command row
        cmd = QHBoxLayout()
        cmd.setSpacing(2)
        self.b_new = self._tool("list-add", _("New"), None, text=_("New"))
        self.new_menu = make_menu(self)
        self.new_menu.aboutToShow.connect(self._fill_new_menu)
        self.b_new.setMenu(self.new_menu)
        self.b_new.setPopupMode(QToolButton.InstantPopup)
        cmd.addWidget(self.b_new)
        cmd.addSpacing(4)
        cmd.addWidget(self._vline())
        cmd.addSpacing(4)
        self.b_cut = self._tool("edit-cut", _("Cut") + "  Ctrl+X", lambda: self.pane().clipboard_set(True))
        self.b_copy = self._tool("edit-copy", _("Copy") + "  Ctrl+C", lambda: self.pane().clipboard_set(False))
        self.b_paste = self._tool("edit-paste", _("Paste") + "  Ctrl+V", self.paste)
        self.b_rename = self._tool("edit-rename", _("Rename") + "  F2", lambda: self.pane().rename())
        self.b_delete = self._tool("edit-delete", _("Delete") + "  Del", self.delete_selected)
        for b in (self.b_cut, self.b_copy, self.b_paste, self.b_rename, self.b_delete):
            cmd.addWidget(b)
        cmd.addSpacing(4)
        cmd.addWidget(self._vline())
        cmd.addSpacing(4)
        self.b_sort = self._tool("view-sort", _("Sort"), None, text=_("Sort"))
        self.sort_menu = make_menu(self)
        self.sort_menu.aboutToShow.connect(self._fill_sort_menu)
        self.b_sort.setMenu(self.sort_menu)
        self.b_sort.setPopupMode(QToolButton.InstantPopup)
        self.b_view = self._tool("view-grid", _("View"), None, text=_("View"))
        self.view_menu = make_menu(self)
        self.view_menu.aboutToShow.connect(self._fill_view_menu)
        self.b_view.setMenu(self.view_menu)
        self.b_view.setPopupMode(QToolButton.InstantPopup)
        cmd.addWidget(self.b_sort)
        cmd.addWidget(self.b_view)
        # trash-only buttons
        self.b_restore = self._tool("edit-undo", _("Restore selected items"), lambda: self.restore_selected(), text=_("Restore"))
        self.b_empty = self._tool("orizon-trash", _("Empty Trash"), self.empty_trash, text=_("Empty Trash"))
        cmd.addWidget(self.b_restore)
        cmd.addWidget(self.b_empty)
        self.b_restore.hide()
        self.b_empty.hide()
        cmd.addStretch(1)
        self.b_more = self._tool("of-ellipsis", _("More"), None)
        self.more_menu = make_menu(self)
        self.more_menu.aboutToShow.connect(self._fill_more_menu)
        self.b_more.setMenu(self.more_menu)
        self.b_more.setPopupMode(QToolButton.InstantPopup)
        cmd.addWidget(self.b_more)
        self.b_details = self._tool("of-panel-right", _("Details pane") + "  Alt+Shift+P", self.toggle_details)
        self.b_details.setCheckable(True)
        cmd.addWidget(self.b_details)
        v.addLayout(cmd)
        return bar

    def _build_body(self):
        body = QWidget()
        body.setObjectName("Body")
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.split = QSplitter(Qt.Horizontal)
        self.split.setHandleWidth(4)
        self.split.setChildrenCollapsible(False)
        self.sidebar = Sidebar(self.theme)
        self.sidebar.setMinimumWidth(170)
        self.sidebar.navigate.connect(self._sidebar_navigate)
        self.sidebar.contextRequested.connect(self._sidebar_menu)
        self.sidebar.dropRequested.connect(self.transfer)
        self.sidebar.pinRequested.connect(self._pin_dropped)
        self.sidebar.orderChanged.connect(self._places_order)
        self.split.addWidget(self.sidebar)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 8, 8)
        wl.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("Card")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(4, 4, 4, 4)
        cl.setSpacing(0)
        self.stack = QStackedWidget()
        self.panesplit = QSplitter(Qt.Horizontal)          # split view: the current tab | the partner tab
        self.panesplit.setHandleWidth(6)
        self.panesplit.setChildrenCollapsible(False)
        self.panesplit.addWidget(self.stack)
        self.right = QWidget()
        self.right_lay = QVBoxLayout(self.right)
        self.right_lay.setContentsMargins(0, 0, 0, 0)
        self.right.hide()
        self.panesplit.addWidget(self.right)
        cl.addWidget(self.panesplit)
        QApplication.instance().focusChanged.connect(self._focus_changed)
        wl.addWidget(self.card, 1)
        self.details = DetailsPane(self.theme)
        wl.addSpacing(8)
        wl.addWidget(self.details)
        self.split.addWidget(wrap)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([230, 900])
        h.addWidget(self.split)
        return body

    def _build_status(self):
        st = QFrame()
        st.setObjectName("StatusBar")
        st.setFixedHeight(32)
        self.statusbar = st
        h = QHBoxLayout(st)
        h.setContentsMargins(14, 0, 8, 0)
        h.setSpacing(2)
        self.lbl_items = QLabel("")
        self.lbl_sel = QLabel("")
        h.addWidget(self.lbl_items)
        h.addWidget(self._vline())
        h.addWidget(self.lbl_sel)
        h.addStretch(1)
        self.sb_details = self._tool("view-list-details", _("Details"), lambda: self.set_view("details"), "Cmd")
        self.sb_icons = self._tool("view-grid", _("Icons"), lambda: self.set_view("icons"), "Cmd")
        for b in (self.sb_details, self.sb_icons):
            b.setCheckable(True)
            b.setIconSize(QSize(16, 16))
            h.addWidget(b)
        return st

    def _build_actions(self):
        def act(text, shortcut, slot, files_only=True, typing=False):
            a = QAction(text, self)
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)

            def run(_c=False, slot=slot):
                if files_only and self.in_settings():
                    return
                if typing and isinstance(QApplication.focusWidget(), QLineEdit):
                    return                              # in a text field the key edits the text
                self._safe(slot)
            a.triggered.connect(run)
            self.addAction(a)
            return a
        act("copy", "Ctrl+C", lambda: self._file_action(lambda p: p.clipboard_set(False)))
        act("cut", "Ctrl+X", lambda: self._file_action(lambda p: p.clipboard_set(True)))
        act("paste", "Ctrl+V", lambda: self._file_action(lambda p: self.paste()))
        act("rename", "F2", lambda: self._file_action(lambda p: p.rename()))
        act("delete", "Del", lambda: self._file_action(lambda p: self.delete_selected()))
        act("delperm", "Shift+Del", lambda: self._file_action(lambda p: self.delete_selected(permanent=True)))
        act("selall", "Ctrl+A", lambda: self._file_action(lambda p: p.select_all()))
        act("newfolder", "Ctrl+Shift+N", lambda: self.pane().new_folder())
        act("newtab", "Ctrl+T", lambda: self.add_tab(), False)
        act("closetab", "Ctrl+W", lambda: self.close_tab(self.tabbar.currentIndex()), False)
        act("newwin", "Ctrl+N", lambda: util.open_new_window(self.pane().token()), False)
        act("undo", "Ctrl+Z", self.undo, typing=True)
        act("redo", ["Ctrl+Y", "Ctrl+Shift+Z"], self.redo, typing=True)
        act("copypath", "Ctrl+Shift+C", lambda: QApplication.clipboard().setText("\n".join(self.pane().selected_paths() or [self._here()])))
        act("invert", "Ctrl+I", lambda: self.pane().invert_selection())
        act("selnone", "Ctrl+Shift+A", lambda: self.pane().select_none())
        act("home", "Alt+Home", lambda: self.pane().go(util.start_location(self.cfg)))
        act("backspace", "Backspace", lambda: self.pane().go_back(), typing=True)
        act("zoom0", "Ctrl+0", self.zoom_reset)
        act("split", "Ctrl+\\", self.toggle_split)
        act("quit", "Ctrl+Q", self.close, False)
        for n in range(1, 10):
            act("tab%d" % n, "Alt+%d" % n, lambda n=n: self.tabbar.setCurrentIndex(min(n, self.tabbar.count()) - 1), False)
        act("back", "Alt+Left", lambda: self.pane().go_back())
        act("fwd", "Alt+Right", lambda: self.pane().go_forward())
        act("up", "Alt+Up", lambda: self.pane().go_up())
        act("refresh", ["F5", "Ctrl+R"], lambda: self.pane().refresh())
        act("addr", ["Ctrl+L", "Alt+D", "F4", "F6"], self.addr.start_edit)
        act("search", ["Ctrl+F", "Ctrl+E", "F3"], self._focus_search)
        act("hidden", "Ctrl+H", self.toggle_hidden)
        act("props", ["Alt+Return", "Alt+Enter"], lambda: self.properties(self.pane().selected_paths() or [self._here()]))
        act("details", "Alt+Shift+P", self.toggle_details)
        act("fullscreen", "F11", self.toggle_fullscreen, False)
        act("settings", "Ctrl+,", self.open_settings, False)
        act("nexttab", ["Ctrl+Tab", "Ctrl+PgDown"], lambda: self._cycle_tab(1), False)
        act("prevtab", ["Ctrl+Shift+Tab", "Ctrl+PgUp"], lambda: self._cycle_tab(-1), False)
        act("v1", "Ctrl+1", lambda: self.set_view("details"))
        act("v2", "Ctrl+2", lambda: self.set_view("icons"))
        act("v3", "Ctrl+3", lambda: self.set_view("list"))
        act("zoomin", ["Ctrl++", "Ctrl+="], lambda: self.zoom(1))
        act("zoomout", "Ctrl+-", lambda: self.zoom(-1))
        act("terminal", "F12", lambda: util.open_terminal(self._here()))
        act("esc", "Esc", self._escape, False)

    def _safe(self, fn, *args):
        """Run a command; a failure goes to the log and the status bar instead of taking the whole app down
        (PyQt aborts the process on an exception that escapes a slot)."""
        try:
            return fn(*args)
        except Exception as e:                       # noqa: BLE001 - the point is to keep the window alive
            util.log_exception()
            self.flash("%s: %s" % (_("Error"), e), 8000)

    def in_settings(self):
        i = self.tabbar.currentIndex()
        return 0 <= i < len(self.tabs) and not isinstance(self.tabs[i], FilePane)

    # ================================================================== frameless window behaviour
    def paintEvent(self, e):
        if not self.csd or self.isMaximized() or self.isFullScreen():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = SHADOW
        r = QRectF(self.rect()).adjusted(m, m, -m, -m)
        for i in range(m):
            a = int(46 * (1 - i / float(m)) ** 2.2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(r.adjusted(-i, -i + 2, i, i + 2), 10 + i, 10 + i)

    def _edges(self, pos):
        if not self.csd or self.isMaximized() or self.isFullScreen():
            return Qt.Edges()
        m, w, h = SHADOW, self.width(), self.height()
        e = Qt.Edges()
        if pos.x() <= m:
            e |= Qt.LeftEdge
        if pos.x() >= w - m:
            e |= Qt.RightEdge
        if pos.y() <= m:
            e |= Qt.TopEdge
        if pos.y() >= h - m:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, e):
        ed = self._edges(e.pos())
        if ed in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        elif ed in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeBDiagCursor)
        elif ed & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif ed & (Qt.TopEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()

    def leaveEvent(self, e):
        self.unsetCursor()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        ed = self._edges(e.pos())
        if e.button() == Qt.LeftButton and ed and self.windowHandle() is not None:
            self.windowHandle().startSystemResize(ed)

    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange:
            mx = self.isMaximized() or self.isFullScreen()
            if self.csd:
                m = 0 if mx else SHADOW
                self.layout().setContentsMargins(m, m, m, m)
                self.b_max.setIcon(self.theme.icon("cap-restore" if mx else "cap-maximize"))
                self.b_max.setToolTip(_("Restore down") if mx else _("Maximize"))
            self._set_max_prop(mx)
        super().changeEvent(e)

    def _set_max_prop(self, mx):
        self._max = "true" if (mx or not self.csd) else "false"
        for w in (self.shell, self.statusbar, self._settings):
            self._apply_max(w)
        if self.csd:
            self.b_close.setProperty("max", self._max)
            repolish(self.b_close)

    def _apply_max(self, w):
        if w is not None:
            w.setProperty("max", self._max)
            repolish(w)

    def toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _escape(self):
        if self.search.hasFocus() or self.search.text():
            self.search.clear()
            self.pane().view().setFocus()
        elif self.isFullScreen():
            self.showNormal()

    # ================================================================== tabs
    @property
    def panes(self):
        """The file tabs (the Settings tab is not among them)."""
        return [t for t in self.tabs if isinstance(t, FilePane)]

    def pane(self):
        """The file tab commands act on: the current one, or the last active one while Settings is shown."""
        i = self.tabbar.currentIndex()
        if 0 <= i < len(self.tabs) and isinstance(self.tabs[i], FilePane):
            w = self.tabs[i]
            if self.partner is not None and self._right_active and w is not self.partner:
                return self.partner
            return w
        if self._last_pane is not None and self._last_pane in self.tabs:
            return self._last_pane
        return self.panes[0]

    def _here(self):
        return self.pane().path

    def _tab_payload(self, i):
        """The location that travels with tab i when it is dragged out (None: Settings stay in their window)."""
        if 0 <= i < len(self.tabs) and isinstance(self.tabs[i], FilePane):
            return self.tabs[i].token()
        return None

    def detach_tab(self, i):
        """The tab was dropped on the desktop: it continues in a window of its own."""
        loc = self._tab_payload(i)
        if loc is None or len(self.tabs) < 2:
            return
        util.open_new_window(loc)
        self.close_tab(i)

    def add_tab(self, path=None, select=True):
        """A new file tab. Without a path it shows the Home folder."""
        if path is None:
            path = util.start_location(self.cfg)
        pane = FilePane(self.cfg, self.theme)
        pane.locationChanged.connect(lambda loc, pn=pane: self._location_changed(pn, loc))
        pane.selectionChanged.connect(lambda pn=pane: self._pane_selection(pn))
        pane.statusMessage.connect(self.flash)
        pane.openTab.connect(lambda p: self.add_tab(p, select=False))
        pane.openWindow.connect(util.open_new_window)
        pane.contextRequested.connect(lambda pos, pn=pane: self.context_menu(pn, pos))
        pane.dropRequested.connect(self.transfer)
        pane.locationRequested.connect(lambda loc, pn=pane: self._safe(self._open_tile, pn, loc))
        pane.driveContext.connect(lambda info, pos: self._safe(self._tile_menu, info, pos))
        pane.zoomRequested.connect(self.zoom)
        pane.contentsChanged.connect(lambda pn=pane: self._pane_contents(pn))
        pane.searchStateChanged.connect(lambda on, pn=pane: self._search_state(pn, on))
        pane.renamed.connect(lambda a, b: self._record(_("Rename"), [("mv", b, a)], [("mv", a, b)]))
        pane.created.connect(lambda p: self._record(_("New item"), [("trash", p)], [("untrash", p)]))
        self.tabs.append(pane)
        self.stack.addWidget(pane)
        idx = self.tabbar.addTab(folder_icon(), "…")
        if select:
            self.tabbar.setCurrentIndex(idx)
        if not pane.go(path):
            pane.go(os.path.expanduser("~"))
        return pane

    def open_settings(self):
        """Settings are a tab of their own (one at most)."""
        if self._settings is not None:
            self.tabbar.setCurrentIndex(self.tabs.index(self._settings))
            return
        page = SettingsPage(self.cfg, self.theme)
        page.changed.connect(lambda key: self._safe(self._settings_changed, key))
        page.restartRequested.connect(self.restart)
        self._settings = page
        self._apply_max(page)
        self.tabs.append(page)
        self.mainstack.addWidget(page)
        idx = self.tabbar.addTab(self.theme.icon("configure"), _("Settings"))
        self.tabbar.setCurrentIndex(idx)

    def _settings_changed(self, key):
        if key == "thumbnails":
            for p in self.panes:
                p.apply_thumbs()
        elif key == "show_hidden":
            for p in self.panes:
                p.apply_hidden()
        elif key == "view":
            self.set_view(self.cfg["view"])

    def restart(self):
        """Start a fresh copy (theme and title bar need it) and close this one."""
        self.cfg.save()
        if util.restart_app([p.token() for p in self.panes]):
            self.close()
        else:
            self.flash(_("Could not restart Files"))

    def close_tab(self, i):
        if not (0 <= i < len(self.tabs)):
            return
        w = self.tabs[i]
        if len(self.tabs) == 1:
            self.close()
            return
        if isinstance(w, FilePane) and len(self.panes) == 1:      # keep a file tab alive next to Settings
            self.add_tab(util.start_location(self.cfg), select=False)
        if w is self.partner:
            self.split_off()
        self.tabs.pop(i)
        self.tabbar.blockSignals(True)
        self.tabbar.removeTab(i)
        self.tabbar.blockSignals(False)
        if isinstance(w, FilePane):
            self.stack.removeWidget(w)
            w.shutdown()
        else:
            self.mainstack.removeWidget(w)
            self._settings = None
        w.deleteLater()
        self._tab_changed(self.tabbar.currentIndex())

    # ----- split view: two tabs side by side
    def split_on(self, w=None):
        """Show the file tab `w` (default: a new tab with the same folder) to the right of the current one."""
        if self.in_settings():
            return
        if w is None:
            w = self.add_tab(self.pane().token(), select=False)
        if w is self.stack.currentWidget():
            return
        if self.partner is not None:
            self.split_off()
        self.stack.removeWidget(w)
        self.right_lay.addWidget(w)
        w.show()
        self.right.show()
        self.partner = w
        total = self.panesplit.width() or 800
        self.panesplit.setSizes([total // 2, total // 2])
        self.tabbar.setCurrentIndex(self.tabs.index(w))
        w.view().setFocus()

    def split_off(self):
        w = self.partner
        if w is None:
            return
        self.partner = None
        self._right_active = False
        self.right_lay.removeWidget(w)
        self.stack.addWidget(w)
        self.right.hide()
        i = self.tabbar.currentIndex()
        if 0 <= i < len(self.tabs) and isinstance(self.tabs[i], FilePane):
            self.stack.setCurrentWidget(self.tabs[i])
            self.sync_ui()

    def toggle_split(self):
        if self.partner is not None:
            self.split_off()
        else:
            self.split_on()

    def _focus_changed(self, old, new):
        if self.partner is None or new is None or not self.isActiveWindow() or self.in_settings():
            return
        if self.right.isAncestorOf(new):
            target = self.partner
        elif self.stack.isAncestorOf(new):
            target = self.stack.currentWidget()
        else:
            return
        if target in self.tabs:
            self.tabbar.setCurrentIndex(self.tabs.index(target))

    def _cycle_tab(self, d):
        n = self.tabbar.count()
        if n > 1:
            self.tabbar.setCurrentIndex((self.tabbar.currentIndex() + d) % n)

    def _tab_changed(self, i):
        if not (0 <= i < len(self.tabs)):
            return
        w = self.tabs[i]
        if isinstance(w, FilePane):
            self._last_pane = w
            self.mainstack.setCurrentWidget(self.files_page)
            if w is self.partner:
                self._right_active = True               # the partner stays on the right; the left one is unchanged
            else:
                self._right_active = False
                self.stack.setCurrentWidget(w)
            self.sync_ui()
        else:
            self.mainstack.setCurrentWidget(w)
            self.setWindowTitle("%s — %s" % (_("Settings"), _("Files")))

    def _tab_menu(self, pos):
        i = self.tabbar.tabAt(pos)
        m = make_menu(self)
        self._act(m, "tab-new", _("New tab"), lambda: self.add_tab())
        if i >= 0:
            w = self.tabs[i]
            if isinstance(w, FilePane):
                self._act(m, "edit-copy", _("Duplicate tab"), lambda: self.add_tab(w.token()))
            m.addSeparator()
            if isinstance(w, FilePane):
                if w is self.partner:
                    self._act(m, "view-split-left-right", _("Close split view"), self.split_off)
                elif i != self.tabbar.currentIndex() and len(self.panes) > 1:
                    self._act(m, "view-split-left-right", _("Open in split view"), lambda: self.split_on(w))
            self._act(m, "window-close", _("Close tab"), lambda: self.close_tab(self.tabs.index(w)))
            self._act(m, "window-close", _("Close other tabs"),
                      lambda: [self.close_tab(j) for j in range(len(self.tabs) - 1, -1, -1) if self.tabs[j] is not w],
                      enabled=len(self.tabs) > 1)
        m.exec_(self.tabbar.mapToGlobal(pos))

    # ================================================================== state sync
    def _tab_title(self, pane):
        if pane.computer:
            return _("This PC")
        if pane.trash:
            return _("Trash")
        return os.path.basename(pane.path.rstrip("/")) or "/"

    def _location_changed(self, pane, loc):
        i = self.tabs.index(pane)
        self.tabbar.setTabText(i, self._tab_title(pane))
        if pane.computer:
            ic = QIcon.fromTheme("computer")
            if ic.isNull():
                ic = self.theme.icon("of-drive")
        else:
            ic = QIcon.fromTheme("user-trash") if pane.trash else folder_icon()
        self.tabbar.setTabIcon(i, ic)
        self.tabbar.setTabToolTip(i, _("This PC") if pane.computer else (loc if not pane.trash else _("Trash")))
        if pane is self.pane() and not self.in_settings():
            self.sync_ui()
            pane.view().setFocus()

    def _pane_selection(self, pane):
        if pane is self.pane() and not self.in_settings():
            self._update_selection_ui()

    def _pane_contents(self, pane):
        if pane is self.pane() and not self.in_settings():
            self._update_status()

    def _search_state(self, pane, on):
        if pane is self.pane() and not self.in_settings():
            self.sync_ui()

    def sync_ui(self):
        p = self.pane()
        self.addr.set_path(p.token())
        self.sidebar.set_current(p.token())
        self.b_back.setEnabled(bool(p.back))
        self.b_fwd.setEnabled(bool(p.fwd))
        self.b_up.setEnabled(p.can_up())
        self.b_restore.setVisible(p.trash)
        self.b_empty.setVisible(p.trash)
        self.b_new.setEnabled(not p.trash and not p.computer)
        self.searchbox.setToolTip(_("Search in {name}").format(name=self._tab_title(p)))
        self.search.setPlaceholderText(_("Search in {name}").format(name=self._tab_title(p)))
        if not p.searching and self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self.setWindowTitle("%s — %s" % (self._tab_title(p), _("Files")))
        self._sync_view_buttons()
        self._update_selection_ui()

    def _sync_view_buttons(self):
        mode = self.pane().mode if self.panes else self.cfg["view"]
        self.sb_details.setChecked(mode == "details")
        self.sb_icons.setChecked(mode in ("icons", "list"))
        self.b_details.setChecked(self.details.isVisible())

    def _update_selection_ui(self):
        p = self.pane()
        paths = p.selected_paths()
        has = bool(paths)
        one = len(paths) == 1
        for b in (self.b_cut, self.b_copy, self.b_delete):
            b.setEnabled(has)
        self.b_cut.setEnabled(has and not p.trash)
        self.b_rename.setEnabled(one and not p.trash and not p.searching)
        self.b_paste.setEnabled(p.can_paste())
        self.b_restore.setEnabled(has or True)
        self.details.update_for(paths, p.icon_for) if self.details.isVisible() else None
        self._update_status()

    def _update_status(self):
        p = self.pane()
        n = p.item_count()
        self.lbl_items.setText(self._tmp_status or plural_items(n))
        paths = p.selected_paths()
        if paths:
            total = 0
            for x in paths:
                try:
                    if os.path.isfile(x):
                        total += os.path.getsize(x)
                except OSError:
                    pass
            txt = _("{n} selected").format(n=len(paths))
            if total:
                txt += "  " + util.human_size(total)
            self.lbl_sel.setText(txt)
        else:
            self.lbl_sel.setText("")

    def flash(self, text, ms=5000):
        self._tmp_status = text
        self.lbl_items.setText(text)
        self._status_timer.start(ms)

    def _clear_flash(self):
        self._tmp_status = ""
        self._update_status()

    # ================================================================== navigation helpers
    def navigate(self, loc):
        if loc.startswith("mount:"):
            self._mount(loc[6:])
            return
        self.pane().go(loc)

    def _sidebar_navigate(self, loc):
        self.navigate(loc)

    def _open_tile(self, pane, loc):
        """A tile of This PC was opened: a folder, a drive, or a partition that has to be mounted first."""
        if loc.startswith("mount:"):
            self._mount(loc[6:], pane)
        else:
            pane.go(loc)

    def _tile_menu(self, info, pos):
        m = make_menu(self)
        loc, kind = info["loc"], info["kind"]
        if kind == "mountme":
            self._act(m, "of-drive", _("Mount"), lambda: self._mount(info["dev"], self.pane()))
        else:
            self._act(m, "document-open", _("Open"), lambda: self.pane().go(loc))
            self._act(m, "tab-new", _("Open in new tab"), lambda: self.add_tab(loc, select=False))
            self._act(m, "window-new", _("Open in new window"), lambda: util.open_new_window(loc))
        m.addSeparator()
        if kind == "drive" and loc != "/":
            self._act(m, "of-eject", _("Eject"), lambda: self._unmount(loc, info.get("dev", "")))
        if kind in ("drive", "mountme"):
            self._act(m, "document-properties", _("Properties"),
                      lambda: self.disk_properties(info.get("path", ""), info.get("dev", ""), info["name"], info["icon"]))
        else:
            self._act(m, "document-properties", _("Properties"), lambda: self.properties([loc]))
        m.exec_(pos)

    def _mount(self, dev, pane=None):
        self.flash(_("Working…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mp = util.mount_device(dev)
        finally:
            QApplication.restoreOverrideCursor()
        self._rebuild_sidebar()
        if mp:
            (pane or self.pane()).go(mp)
        else:
            self.flash(_("Could not mount “{name}”").format(name=dev))

    def _poll_volumes(self):
        self._vol_ticks += 1
        try:
            sig = (tuple((v[0], v[1]) for v in util.volumes()), tuple(util.unmounted_partitions()), util.trash_count() > 0)
        except Exception:
            return
        if sig != self._vol_sig or self._vol_ticks % 10 == 0:
            self._vol_sig = sig
            self._rebuild_sidebar()

    def open_location(self, path, select=None):
        pane = self.pane()
        pane.go(path)
        if select:
            pane.select_paths([select])

    # ================================================================== search box
    def _focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _search_text(self, text):
        p = self.pane()
        if p.searching and not text:
            p.exit_search()
            return
        p.filter_names(text)

    def _search_enter(self):
        t = self.search.text().strip()
        if t:
            self.pane().proxy.set_pattern("")
            self.pane().start_search(t)

    # ================================================================== operations
    def _file_action(self, fn):
        w = QApplication.focusWidget()
        if isinstance(w, QLineEdit):
            return
        fn(self.pane())

    def paste(self):
        p = self.pane()
        paths, cut = FilePane.clipboard_paths()
        if not paths:
            self.flash(_("Nothing to paste"))
            return
        if p.trash or p.searching:
            return
        self.start_op("move" if cut else "copy", paths, p.path)
        if cut:
            QApplication.clipboard().clear()
            for pn in self.panes:
                pn.model.cut_paths = set()

    def transfer(self, urls, target, move):
        if target == util.TRASH_URI:
            self.start_op("trash", urls)
            return
        if not os.path.isdir(target):
            return
        self.start_op("move" if move else "copy", urls, target)

    def delete_selected(self, permanent=False):
        p = self.pane()
        paths = p.selected_paths()
        if not paths:
            return
        if p.trash or permanent or util.in_trash(paths[0]):
            self.delete_permanently(paths)
        else:
            self.start_op("trash", paths)

    def delete_permanently(self, paths):
        if self.cfg["confirm_delete"]:
            if len(paths) == 1:
                txt = _("“{name}” will be deleted permanently. This cannot be undone.").format(name=os.path.basename(paths[0]))
            else:
                txt = _("{n} items will be deleted permanently. This cannot be undone.").format(n=len(paths))
            if not confirm(self, _("Delete permanently?"), txt, _("Delete permanently")):
                return
        self.start_op("delete", paths)

    def restore_selected(self, everything=False):
        p = self.pane()
        if not p.trash:
            return
        if everything:
            names = os.listdir(util.trash_files_dir())
        else:
            names = [i.data(Qt.UserRole + 43) for i in p.sel.selectedIndexes() if i.column() == 0]
            if not names:
                names = os.listdir(util.trash_files_dir())
        self.start_op("restore", names)

    def empty_trash(self):
        if util.trash_count() == 0:
            return
        if confirm(self, _("Empty the Trash?"), _("All items in the Trash will be deleted permanently."), _("Empty Trash")):
            self.start_op("empty", [])

    def start_op(self, kind, sources, target=None, extra=None):
        if not sources and kind != "empty":
            return
        w = OpWorker(kind, sources, target, extra, self)
        title = _(OpWorker.TITLES[kind])
        dlg = ProgressDialog(w, title, self)
        w.conflict.connect(lambda s, d, isd, ww=w: self._conflict(ww, s, d, isd))
        w.finishedOps.connect(lambda res, errs, ww=w, dd=dlg, k=kind: self._op_done(ww, dd, k, res, errs))
        self._ops.add(w)
        QTimer.singleShot(600, lambda: dlg.show() if (w in self._ops and w.isRunning()) else None)
        w.start()

    def _conflict(self, worker, src, dst, is_dir):
        d = ConflictDialog(src, dst, is_dir, self)
        d.exec_()
        worker.resolve(d.choice, d.apply_all())

    def _op_done(self, worker, dlg, kind, results, errors):
        dlg.close()
        dlg.deleteLater()
        self._record_op(worker, kind, results)
        self._ops.discard(worker)
        worker.wait(1000)
        worker.deleteLater()
        if errors:
            info_box(self, _("Error"), _("Some items could not be processed:"), "\n".join(errors[:40]))
        p = self.pane()
        if kind in ("copy", "move", "restore", "compress", "extract") and results:
            p.select_paths(results)
        if kind in ("trash", "delete", "empty", "restore"):
            self._rebuild_sidebar()
        self._update_selection_ui()

    # ================================================================== undo / redo
    # Steps: ("mv", from, to) | ("trash", path) | ("untrash", path: where the item was before it was trashed)
    def _record(self, label, undo, redo):
        if not undo:
            return
        self._undo.append((label, undo, redo))
        del self._undo[:-50]
        self._redo.clear()

    def _record_op(self, worker, kind, results):
        if worker.replaced or not results:
            return
        trash = lambda ps: [("trash", p) for p in ps]
        untrash = lambda ps: [("untrash", p) for p in ps]
        if kind == "move" and worker.pairs:
            self._record(_("Moving"), [("mv", d, s) for s, d in worker.pairs], [("mv", s, d) for s, d in worker.pairs])
        elif kind == "copy" and worker.pairs:
            dst = [d for _s, d in worker.pairs]
            self._record(_("Copying"), trash(dst), untrash(dst))
        elif kind == "trash":
            self._record(_("Moving to Trash"), untrash(results), trash(results))
        elif kind == "restore":
            self._record(_("Restoring"), trash(results), untrash(results))
        elif kind == "compress" or (kind == "extract" and worker.extra == "folder"):
            self._record(_("Compressing") if kind == "compress" else _("Extracting"), trash(results), untrash(results))

    def _run_steps(self, steps):
        errs = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for st in steps:
                try:
                    if st[0] == "mv":
                        a, b = st[1], st[2]
                        if not os.path.lexists(a):
                            raise OSError(_("“{path}” does not exist.").format(path=a))
                        if os.path.lexists(b):
                            raise OSError(_("A file named “{name}” already exists in this location.").format(name=os.path.basename(b)))
                        os.makedirs(os.path.dirname(b), exist_ok=True)
                        shutil.move(a, b)
                    elif st[0] == "trash":
                        err = util.trash_item(st[1])
                        if err:
                            raise OSError(err)
                    elif st[0] == "untrash":
                        name = util.find_trashed(st[1])
                        if not name:
                            raise OSError(_("It is not in the Trash any more"))
                        _dest, err = util.restore_item(name)
                        if err:
                            raise OSError(err)
                except (OSError, shutil.Error) as ex:
                    errs.append("%s: %s" % (os.path.basename(st[1]), ex))
        finally:
            QApplication.restoreOverrideCursor()
        self._rebuild_sidebar()
        return errs

    def undo(self):
        self._step_history(self._undo, self._redo, 1, _("Undone: {name}"), _("Nothing to undo"))

    def redo(self):
        self._step_history(self._redo, self._undo, 2, _("Redone: {name}"), _("Nothing to redo"))

    def _step_history(self, src, dst, which, done_text, empty_text):
        if not src:
            self.flash(empty_text)
            return
        entry = src.pop()
        errs = self._run_steps(entry[which])
        if errs:
            info_box(self, _("Error"), _("Some items could not be processed:"), "\n".join(errs[:40]))
        else:
            dst.append(entry)
            self.flash(done_text.format(name=entry[0]))

    # ================================================================== archives
    def compress(self, paths, fmt):
        self.start_op("compress", paths, extra=fmt)

    def extract(self, paths, to_folder):
        self.start_op("extract", paths, os.path.dirname(paths[0]), "folder" if to_folder else "here")

    # ================================================================== view / sort / options
    def set_view(self, mode, size=None):
        for p in self.panes:
            p.set_view(mode, size)
        self.cfg["view"] = mode
        self._sync_view_buttons()

    def zoom(self, d):
        cur = self.cfg["icon_size"]
        steps = ZOOM_STEPS
        i = min(range(len(steps)), key=lambda k: abs(steps[k] - cur))
        i = max(0, min(len(steps) - 1, i + (1 if d > 0 else -1)))
        if self.pane().mode != "icons":
            self.set_view("icons", steps[i])
        for p in self.panes:
            p.set_zoom(steps[i])

    def zoom_reset(self):
        self.set_view("icons", 64)
        for p in self.panes:
            p.set_zoom(64)

    def toggle_details(self):
        self.details.setVisible(not self.details.isVisible())
        self.cfg["details_pane"] = self.details.isVisible()
        self._sync_view_buttons()
        self._update_selection_ui()

    def toggle_hidden(self):
        self.cfg["show_hidden"] = not self.cfg["show_hidden"]
        for p in self.panes:
            p.apply_hidden()

    def sort_by(self, col, desc=None):
        if desc is None:
            desc = self.cfg["sort_desc"]
        for p in self.panes:
            p.sort_by(col, desc)

    def properties(self, paths):
        paths = [p for p in paths if p]
        if not paths:
            return
        d = PropertiesDialog(paths, self.theme, self.pane().icon_for, self)
        d.exec_()

    def disk_properties(self, path, dev, name, icon):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info = util.disk_info(path, dev)
        finally:
            QApplication.restoreOverrideCursor()
        DiskPropertiesDialog(info, name, icon, self.theme, self).exec_()

    def about(self):
        m = QMessageBox(self)
        m.setWindowTitle(_("About Files"))
        m.setIconPixmap(self._app_icon().pixmap(QSize(64, 64)))
        m.setText("<b>%s %s</b><br>%s<br><br>© freesof" % (_("Files"), VERSION, _("Files — a file manager for ORIZON")))
        m.exec_()

    # ================================================================== menus
    # Menus are plain QMenus: the system style draws them (and the theme's icons are used when the icon theme has them).
    def _menu_icon(self, glyph):
        if not glyph:
            return QIcon()
        return QIcon.fromTheme(glyph, self.theme.icon(glyph))

    def _act(self, menu, glyph, text, slot, hint="", enabled=True, danger=False):
        t = text + ("\t" + hint if hint else "")
        a = menu.addAction(self._menu_icon(glyph), t)
        # run after the menu has closed: a command that opens an editor or a dialog must not fight the pop-up for focus
        a.triggered.connect(lambda _c=False, s=slot: QTimer.singleShot(0, lambda: self._safe(s)))
        a.setEnabled(enabled)
        return a

    def _templates_dir(self):
        for d in (util.user_dir("templates"), os.path.expanduser("~/Templates"), os.path.expanduser("~/Шаблоны")):
            if d and os.path.isdir(d):
                return d
        return ""

    def _fill_new_menu(self):
        m = self.new_menu
        m.clear()
        try:
            p = self.pane()
            self._act(m, "folder-new", _("Folder"), p.new_folder, "Ctrl+Shift+N")
            self._act(m, "document-new", _("Text file"), p.new_file)
            tdir = self._templates_dir()
            try:
                tpl = sorted(f for f in os.listdir(tdir) if tdir and os.path.isfile(os.path.join(tdir, f))
                             and not f.startswith(".") and not f.endswith(".desktop"))
            except OSError:
                tpl = []
            if tpl:
                m.addSeparator()
                for f in tpl[:25]:
                    self._act(m, "of-file", os.path.splitext(f)[0], lambda ff=f: p.new_file(ff, os.path.join(tdir, ff)))
        except Exception:                           # noqa: BLE001 - never let the menu take the app down
            util.log_exception()

    def _sort_items(self, m):
        col, desc = self.cfg["sort_column"], self.cfg["sort_desc"]
        g = QActionGroup(m)
        for c, label in ((0, _("Name")), (1, _("Size")), (2, _("Type")), (3, _("Date modified"))):
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(c == col)
            a.setActionGroup(g)
            a.triggered.connect(lambda _c=False, cc=c: self.sort_by(cc))
        m.addSeparator()
        g2 = QActionGroup(m)
        for d, label in ((False, _("Ascending")), (True, _("Descending"))):
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(d == desc)
            a.setActionGroup(g2)
            a.triggered.connect(lambda _c=False, dd=d: self.sort_by(self.cfg["sort_column"], dd))

    def _fill_sort_menu(self):
        self.sort_menu.clear()
        self._sort_items(self.sort_menu)

    def _fill_view_menu(self):
        self._view_items(self.view_menu)

    def _view_items(self, m):
        m.clear()
        p = self.pane()
        size = self.cfg["icon_size"]
        g = QActionGroup(m)
        for key, label, glyph, sz in (("icons", _("Extra large icons"), "view-grid", 144), ("icons", _("Large icons"), "view-grid", 96),
                                      ("icons", _("Medium icons"), "view-grid", 64), ("icons", _("Small icons"), "view-grid", 40),
                                      ("list", _("List"), "view-list-text", None), ("details", _("Details"), "view-list-details", None)):
            a = m.addAction(self._menu_icon(glyph), label)
            a.setCheckable(True)
            a.setActionGroup(g)
            a.setChecked(p.mode == key and (sz is None or abs(size - sz) < 16 and sz == min((144, 96, 64, 40), key=lambda s: abs(s - size))))
            a.triggered.connect(lambda _c=False, k=key, s=sz: self.set_view(k, s) if s else self.set_view(k))
        m.addSeparator()
        a = m.addAction(self._menu_icon("of-panel-right"), _("Details pane"))
        a.setCheckable(True)
        a.setChecked(self.details.isVisible())
        a.triggered.connect(self.toggle_details)
        a = m.addAction(self._menu_icon("view-visible"), _("Show hidden files"))
        a.setCheckable(True)
        a.setChecked(self.cfg["show_hidden"])
        a.triggered.connect(self.toggle_hidden)

    def _fill_more_menu(self):
        m = self.more_menu
        m.clear()
        self._act(m, "edit-undo", _("Undo"), self.undo, "Ctrl+Z", enabled=bool(self._undo))
        self._act(m, "edit-redo", _("Redo"), self.redo, "Ctrl+Y", enabled=bool(self._redo))
        m.addSeparator()
        self._act(m, "edit-select-all", _("Select all"), lambda: self.pane().select_all(), "Ctrl+A")
        self._act(m, "of-select-none", _("Select none"), lambda: self.pane().select_none())
        self._act(m, "of-select-invert", _("Invert selection"), lambda: self.pane().invert_selection())
        m.addSeparator()
        a = m.addAction(self._menu_icon("view-split-left-right"), _("Split view"))
        a.setCheckable(True)
        a.setChecked(self.partner is not None)
        a.triggered.connect(lambda _c=False: self._safe(self.toggle_split))
        self._act(m, "utilities-terminal", _("Open terminal here"), lambda: util.open_terminal(self._here()), "F12")
        self._act(m, "document-properties", _("Properties"), lambda: self.properties(self.pane().selected_paths() or [self._here()]), "Alt+Enter")
        m.addSeparator()
        if self.isFullScreen():
            self._act(m, "cap-fullscreen-exit", _("Exit full screen"), self.toggle_fullscreen, "F11")
        else:
            self._act(m, "cap-fullscreen", _("Full screen"), self.toggle_fullscreen, "F11")
        self._act(m, "configure", _("Settings"), self.open_settings, "Ctrl+,")
        self._act(m, "help-about", _("About Files"), self.about)

    def _sort_submenu(self, parent):
        sm = make_menu(parent, _("Sort"))
        self._sort_items(sm)
        return sm

    def _view_menu_sub(self, parent):
        vm = make_menu(parent, _("View"))
        self._view_items(vm)
        return vm

    def context_menu(self, pane, pos):
        paths = pane.selected_paths()
        m = make_menu(self)
        if pane.searching:
            self._search_context(m, pane, paths)
        elif pane.trash:
            if paths:
                self._act(m, "edit-undo", _("Restore"), lambda: self.restore_selected())
                self._act(m, "edit-delete", _("Delete permanently"), lambda: self.delete_permanently(paths), "Shift+Del")
                m.addSeparator()
                self._act(m, "document-properties", _("Properties"), lambda: self.properties(paths), "Alt+Enter")
            else:
                self._act(m, "edit-undo", _("Restore all"), lambda: self.restore_selected(everything=True), enabled=util.trash_count() > 0)
                self._act(m, "orizon-trash", _("Empty Trash"), self.empty_trash, enabled=util.trash_count() > 0)
                m.addSeparator()
                m.addMenu(self._view_menu_sub(m))
                m.addMenu(self._sort_submenu(m))
        elif paths:
            self._item_menu(m, pane, paths)
        else:
            self._background_menu(m, pane)
        m.exec_(pos)

    def _service_actions(self, m, paths):
        """The entries other installed programs add to the context menu (KDE service menus), as in Dolphin."""
        try:
            entries = util.service_menu_actions(paths)
        except Exception:                           # noqa: BLE001
            util.log_exception()
            return
        if not entries:
            return
        m.addSeparator()
        subs, actions = {}, None
        for e in entries:
            if e["top"]:
                target = m
            elif e["submenu"]:
                target = subs.get(e["submenu"])
                if target is None:
                    target = subs[e["submenu"]] = make_menu(m, e["submenu"])
                    m.addMenu(target)
            else:
                if actions is None:
                    actions = make_menu(m, _("Actions"))
                    m.addMenu(actions)
                target = actions
            ic = QIcon.fromTheme(e["icon"]) if e["icon"] else QIcon()
            a = target.addAction(ic, e["name"])
            a.triggered.connect(lambda _c=False, l=e["launch"]: QTimer.singleShot(0, lambda: self._safe(l)))

    def _item_menu(self, m, pane, paths):
        th = self.theme
        one = len(paths) == 1
        p0 = paths[0]
        isdir = one and os.path.isdir(p0)
        dirs_only = all(os.path.isdir(x) for x in paths)
        cb_paths, cb_cut = FilePane.clipboard_paths()
        self._act(m, "document-open", _("Open"), pane.open_selected, "Enter")
        if isdir:
            self._act(m, "tab-new", _("Open in new tab"), lambda: self.add_tab(p0, select=False))
            self._act(m, "window-new", _("Open in new window"), lambda: util.open_new_window(p0))
        elif one:
            apps = util.apps_for(p0)
            sub = make_menu(m, _("Open with"))
            sub.setIcon(self._menu_icon("of-open-with"))
            for name, icon, launch, appid in apps[:12]:
                a = sub.addAction(QIcon.fromTheme(icon) if icon else QIcon(), name)
                a.triggered.connect(lambda _c=False, l=launch: QTimer.singleShot(0, lambda: self._safe(l, [p0])))
            if apps:
                sub.addSeparator()
            self._act(sub, "of-open-with", _("Other application…"), lambda: self._choose_app(p0))
            m.addMenu(sub)
        m.addSeparator()
        self._act(m, "edit-cut", _("Cut"), lambda: pane.clipboard_set(True), "Ctrl+X")
        self._act(m, "edit-copy", _("Copy"), lambda: pane.clipboard_set(False), "Ctrl+C")
        if isdir and cb_paths:
            self._act(m, "edit-paste", _("Paste"), lambda: self.start_op("move" if cb_cut else "copy", cb_paths, p0), "Ctrl+V")
        self._act(m, "edit-copy-path", _("Copy path"), lambda: QApplication.clipboard().setText("\n".join(paths)))
        m.addSeparator()
        self._act(m, "edit-rename", _("Rename"), pane.rename, "F2", enabled=one and not pane.searching)
        self._act(m, "edit-delete", _("Move to Trash"), self.delete_selected, "Del")
        m.addSeparator()
        if dirs_only:
            on = not all(self.is_pinned(x) for x in paths)
            self._act(m, "orizon-pin" if on else "of-pin-off", _("Pin to Quick access") if on else _("Unpin from Quick access"),
                      lambda: self.pin_many(paths, on))
        cm = make_menu(m, _("Compress to"))
        cm.setIcon(self._menu_icon("archive-insert"))
        self._act(cm, "archive-insert", "ZIP", lambda: self.compress(paths, "zip"))
        self._act(cm, "archive-insert", "tar.gz", lambda: self.compress(paths, "tar.gz"))
        m.addMenu(cm)
        if one and p0.lower().endswith((".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".7z", ".rar")):
            self._act(m, "archive-extract", _("Extract here"), lambda: self.extract(paths, False))
            self._act(m, "archive-extract", _("Extract to folder"), lambda: self.extract(paths, True))
        self._act(m, "utilities-terminal", _("Open terminal here"), lambda: util.open_terminal(p0 if isdir else os.path.dirname(p0)))
        self._service_actions(m, paths)
        m.addSeparator()
        self._act(m, "document-properties", _("Properties"), lambda: self.properties(paths), "Alt+Enter")

    def _background_menu(self, m, pane):
        m.addMenu(self._view_menu_sub(m))
        m.addMenu(self._sort_submenu(m))
        self._act(m, "view-refresh", _("Refresh"), pane.refresh, "F5")
        m.addSeparator()
        nm = make_menu(m, _("New"))
        nm.setIcon(self._menu_icon("list-add"))
        self._act(nm, "folder-new", _("Folder"), pane.new_folder, "Ctrl+Shift+N")
        self._act(nm, "document-new", _("Text file"), pane.new_file)
        m.addMenu(nm)
        self._act(m, "edit-paste", _("Paste"), self.paste, "Ctrl+V", enabled=pane.can_paste())
        self._act(m, "edit-undo", _("Undo"), self.undo, "Ctrl+Z", enabled=bool(self._undo))
        self._act(m, "edit-redo", _("Redo"), self.redo, "Ctrl+Y", enabled=bool(self._redo))
        m.addSeparator()
        on = not self.is_pinned(pane.path)
        self._act(m, "orizon-pin" if on else "of-pin-off", _("Pin to Quick access") if on else _("Unpin from Quick access"),
                  lambda: self.pin(pane.path, on))
        self._act(m, "utilities-terminal", _("Open terminal here"), lambda: util.open_terminal(pane.path), "F12")
        a = m.addAction(self._menu_icon("view-visible"), _("Show hidden files") + "\tCtrl+H")
        a.setCheckable(True)
        a.setChecked(self.cfg["show_hidden"])
        a.triggered.connect(self.toggle_hidden)
        self._service_actions(m, [pane.path])
        m.addSeparator()
        self._act(m, "document-properties", _("Properties"), lambda: self.properties([pane.path]), "Alt+Enter")

    def _search_context(self, m, pane, paths):
        if not paths:
            return
        self._act(m, "document-open", _("Open"), pane.open_selected, "Enter")
        if len(paths) == 1:
            self._act(m, "document-open-folder", _("Location") + ": " + os.path.dirname(paths[0]), lambda: self._reveal(paths[0]))
        self._act(m, "edit-copy-path", _("Copy path"), lambda: QApplication.clipboard().setText("\n".join(paths)))
        self._act(m, "document-properties", _("Properties"), lambda: self.properties(paths), "Alt+Enter")

    def _reveal(self, path):
        pane = self.pane()
        pane.exit_search()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        pane.go(os.path.dirname(path))
        pane.select_paths([path])

    def _choose_app(self, path):
        apps = util.all_apps()
        if not apps:
            self.flash(_("Could not open “{name}”").format(name=os.path.basename(path)))
            return
        d = AppChooser(apps, self.theme, self)
        if d.exec_() and d.chosen():
            name, icon, launch, appid = d.chosen()
            launch([path])
            if d.always.isChecked():
                util.set_default_app(path, appid)

    # ================================================================== Quick access (pin / unpin)
    def is_pinned(self, path):
        key = util.place_key(path)
        if key in [p for _k, _l, p, _i in util.standard_places()] + [util.TRASH_URI]:
            return key not in self.cfg["hidden_places"]
        return key in [util.place_key(p) for p in self.cfg["pinned"]]

    def pin(self, path, on):
        """Pin a folder to Quick access, or unpin it. The standard entries (Home, Desktop, ..., Trash) are only hidden."""
        key = util.place_key(path)
        std = [p for _k, _l, p, _i in util.standard_places()] + [util.TRASH_URI, util.COMPUTER_URI]
        hidden, pins = self.cfg["hidden_places"], self.cfg["pinned"]
        if key in std:
            if on and key in hidden:
                hidden.remove(key)
            elif not on and key not in hidden:
                hidden.append(key)
        else:
            pins[:] = [p for p in pins if util.place_key(p) != key]
            if on:
                pins.append(key)
        self.cfg.save()
        self._rebuild_sidebar()

    def pin_many(self, paths, on):
        for p in paths:
            self.pin(p, on)

    def _pin_dropped(self, paths):
        for p in paths:
            if os.path.isdir(p):
                self.pin(p, True)
        self.flash(_("Pinned to Quick access"))

    def _places_order(self, keys):
        self.cfg["order"] = list(keys)
        self.cfg.save()
        self._rebuild_sidebar()

    def move_place(self, path, d):
        keys = self.sidebar.quick_keys()
        if path in keys:
            i = keys.index(path)
            j = i + d
            if 0 <= j < len(keys):
                keys[i], keys[j] = keys[j], keys[i]
                self._places_order(keys)

    def reset_places(self):
        self.cfg["hidden_places"] = []
        self.cfg["order"] = []
        self.cfg.save()
        self._rebuild_sidebar()

    def _sidebar_menu(self, item, pos):
        m = make_menu(self)
        if item is None:
            self._act(m, "view-refresh", _("Restore default Quick access"), self.reset_places,
                      enabled=bool(self.cfg["hidden_places"] or self.cfg["order"]))
            m.exec_(pos)
            return
        from .widgets import ROLE_DEV, ROLE_KIND, ROLE_PATH
        kind, path, dev = item.data(0, ROLE_KIND), item.data(0, ROLE_PATH), item.data(0, ROLE_DEV)
        if kind == "header":
            return
        if kind == "mountme":
            self._act(m, "of-drive", _("Mount"), lambda: self._mount(dev))
            m.addSeparator()
            self._act(m, "document-properties", _("Properties"), lambda: self.disk_properties("", dev, item.text(0), item.icon(0)))
        else:
            self._act(m, "document-open", _("Open"), lambda: self.pane().go(path))
            self._act(m, "tab-new", _("Open in new tab"), lambda: self.add_tab(path, select=False))
            self._act(m, "window-new", _("Open in new window"), lambda: util.open_new_window(path))
            if kind in ("place", "pinned"):
                m.addSeparator()
                keys = self.sidebar.quick_keys()
                pos = keys.index(path) if path in keys else -1
                self._act(m, "go-up", _("Move up"), lambda: self.move_place(path, -1), enabled=pos > 0)
                self._act(m, "go-down", _("Move down"), lambda: self.move_place(path, 1), enabled=0 <= pos < len(keys) - 1)
                self._act(m, "of-pin-off", _("Unpin from Quick access"), lambda: self.pin(path, False))
                if path == util.TRASH_URI:
                    self._act(m, "orizon-trash", _("Empty Trash"), self.empty_trash, enabled=util.trash_count() > 0)
                elif path != util.COMPUTER_URI:
                    self._act(m, "document-properties", _("Properties"), lambda: self.properties([path]), "Alt+Enter")
            if kind == "drive":
                m.addSeparator()
                if path != "/":
                    self._act(m, "of-eject", _("Eject"), lambda: self._unmount(path, dev))
                self._act(m, "document-properties", _("Properties"), lambda: self.disk_properties(path, dev, item.text(0), item.icon(0)))
        m.exec_(pos)

    def _unmount(self, path, dev):
        if not self.pane().computer and self.pane().path.startswith(path):
            self.pane().go(os.path.expanduser("~"))
        if not util.unmount_path(path, dev):
            self.flash(_("Could not eject “{name}”").format(name=path))
        self._rebuild_sidebar()

    # ================================================================== closing
    def closeEvent(self, e):
        if not (self.isMaximized() or self.isFullScreen()):
            self.cfg["width"], self.cfg["height"] = self.width(), self.height()
        self.cfg.save()
        for p in self.panes:
            p.shutdown()
        for w in list(self._ops):
            w.cancel()
            w.wait(1500)
        super().closeEvent(e)
