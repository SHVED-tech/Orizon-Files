"""The tab strip of the title bar: drawn by hand (an even, centred close cross), tabs can be reordered with the mouse,
dragged out of the window (a new window) and dropped into another Files window, like in a browser."""
from PyQt5.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QDrag, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QToolTip, QWidget

TAB_MIME = "application/x-orizon-files-tab"
TAB_H = 34
TAB_MAX, TAB_PREF_MIN, TAB_MIN = 220, 120, 64
CLOSE = 16                      # close hit box (px); the cross inside is 8 px
PAD_L, PAD_R, ICON = 12, 8, 16
GAP = 2


def qcolor(s):
    """'#rrggbb' or 'rgba(r,g,b,a)' (the theme's QSS colours) -> QColor."""
    s = str(s)
    if s.startswith("rgba"):
        r, g, b, a = [int(float(x)) for x in s[s.index("(") + 1:s.index(")")].split(",")]
        return QColor(r, g, b, a)
    return QColor(s)


class _Tab:
    __slots__ = ("text", "icon", "tip")

    def __init__(self, icon, text):
        self.icon, self.text, self.tip = icon, text, ""


class TabStrip(QWidget):
    currentChanged = pyqtSignal(int)
    tabMoved = pyqtSignal(int, int)
    closeRequested = pyqtSignal(int)
    contextRequested = pyqtSignal(QPoint)            # position inside the strip
    detachRequested = pyqtSignal(int)                # the tab was dropped outside every window
    tabDropped = pyqtSignal(str)                     # a tab from another window arrived (its location)

    def __init__(self, theme, payload, parent=None):
        """`payload(i)` returns the location string that travels with tab i (None: the tab cannot leave)."""
        super().__init__(parent)
        self.theme, self.payload = theme, payload
        self._tabs = []
        self._cur = -1
        self._hover = -1                # tab under the mouse
        self._hover_close = False
        self._press = -1
        self._press_pos = QPoint()
        self._press_close = False
        self._dragging = False
        self._drop_at = -1
        self.setMouseTracking(True)
        self.setFixedHeight(TAB_H)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.NoContextMenu)

    # ------------------------------------------------------------------ QTabBar-like API
    def count(self):
        return len(self._tabs)

    def currentIndex(self):
        return self._cur

    def setCurrentIndex(self, i):
        if not (0 <= i < len(self._tabs)) or i == self._cur:
            return
        self._cur = i
        self.update()
        self.currentChanged.emit(i)

    def addTab(self, icon, text):
        self._tabs.append(_Tab(icon, text))
        if self._cur < 0:
            self._cur = 0
        self.updateGeometry()
        self.update()
        return len(self._tabs) - 1

    def removeTab(self, i):
        if not (0 <= i < len(self._tabs)):
            return
        del self._tabs[i]
        if not self._tabs:
            self._cur = -1
        elif i < self._cur:
            self._cur -= 1
        elif self._cur >= len(self._tabs):
            self._cur = len(self._tabs) - 1
        self._hover = -1
        self.updateGeometry()
        self.update()

    def moveTab(self, a, b):
        t = self._tabs.pop(a)
        self._tabs.insert(b, t)
        if self._cur == a:
            self._cur = b
        elif a < self._cur <= b:
            self._cur -= 1
        elif b <= self._cur < a:
            self._cur += 1
        self.tabMoved.emit(a, b)
        self.update()

    def setTabText(self, i, text):
        self._tabs[i].text = text
        self.updateGeometry()
        self.update()

    def setTabIcon(self, i, icon):
        self._tabs[i].icon = icon
        self.update()

    def setTabToolTip(self, i, tip):
        self._tabs[i].tip = tip

    def tabAt(self, pos):
        for i, r in enumerate(self._rects()):
            if r.contains(pos):
                return i
        return -1

    # ------------------------------------------------------------------ geometry
    def _pref(self, t):
        w = PAD_L + ICON + 8 + QFontMetrics(self.font()).horizontalAdvance(t.text) + 8 + CLOSE + PAD_R
        return max(TAB_PREF_MIN, min(TAB_MAX, w))

    def sizeHint(self):
        return QSize(sum(self._pref(t) + GAP for t in self._tabs) + 2, TAB_H)

    def minimumSizeHint(self):
        return QSize(max(1, len(self._tabs)) * (TAB_MIN + GAP), TAB_H)

    def _rects(self):
        n = len(self._tabs)
        if not n:
            return []
        prefs = [self._pref(t) for t in self._tabs]
        avail = max(1, self.width() - GAP * n)
        if sum(prefs) > avail:
            scale = avail / float(sum(prefs))
            prefs = [max(TAB_MIN, int(p * scale)) for p in prefs]
        out, x = [], 0
        for p in prefs:
            out.append(QRect(x + GAP // 2, 0, p, TAB_H))
            x += p + GAP
        return out

    @staticmethod
    def _close_rect(r):
        return QRect(r.right() - PAD_R - CLOSE + 1, r.top() + (r.height() - CLOSE) // 2, CLOSE, CLOSE)

    # ------------------------------------------------------------------ painting
    def _draw_tab(self, p, r, t, selected, hover, close_hover):
        c = self.theme.c
        if selected:
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(c["tabsel"]))
            p.drawRoundedRect(QRectF(r), 8, 8)
        elif hover:
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(c["hover"]))
            p.drawRoundedRect(QRectF(r), 8, 8)
        fg = qcolor(c["text"] if selected else c["muted"])
        ix = r.left() + PAD_L
        iy = r.top() + (r.height() - ICON) // 2
        if not t.icon.isNull():
            p.drawPixmap(ix, iy, t.icon.pixmap(QSize(ICON, ICON)))
        cr = self._close_rect(r)
        tx = ix + ICON + 8
        tw = max(0, cr.left() - 6 - tx)
        p.setPen(fg)
        fm = p.fontMetrics()
        p.drawText(QRect(tx, r.top(), tw, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(t.text, Qt.ElideRight, tw))
        # the close cross: centred in a pixel-exact box, same size on every tab
        if close_hover:
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(c["press"]))
            p.drawEllipse(QRectF(cr))
        pen = QPen(qcolor(c["text"] if (selected or hover) else c["muted"]), 1.4)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        cx, cy, d = cr.left() + CLOSE / 2.0, cr.top() + CLOSE / 2.0, 3.6
        p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        p.drawLine(QPointF(cx - d, cy + d), QPointF(cx + d, cy - d))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rects = self._rects()
        for i, (r, t) in enumerate(zip(rects, self._tabs)):
            self._draw_tab(p, r, t, i == self._cur, i == self._hover, i == self._hover and self._hover_close)
        if self._drop_at >= 0 and rects:
            x = rects[self._drop_at].left() - 1 if self._drop_at < len(rects) else rects[-1].right() + 1
            p.setPen(QPen(self.theme.accent, 2))
            p.drawLine(x, 5, x, TAB_H - 5)
        p.end()

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, e):
        i = self.tabAt(e.pos())
        if e.button() == Qt.RightButton:
            if i >= 0:
                self.setCurrentIndex(i)
            self.contextRequested.emit(e.pos())
            return
        if e.button() == Qt.MiddleButton and i >= 0:
            self.closeRequested.emit(i)
            return
        if e.button() != Qt.LeftButton or i < 0:
            return
        self._press, self._press_pos = i, e.pos()
        self._press_close = self._close_rect(self._rects()[i]).contains(e.pos())
        if not self._press_close:
            self.setCurrentIndex(i)

    def mouseMoveEvent(self, e):
        rects = self._rects()
        i = self.tabAt(e.pos())
        hc = i >= 0 and self._close_rect(rects[i]).contains(e.pos())
        if (i, hc) != (self._hover, self._hover_close):
            self._hover, self._hover_close = i, hc
            self.update()
        if not (e.buttons() & Qt.LeftButton) or self._press < 0 or self._press_close:
            return
        if (e.pos() - self._press_pos).manhattanLength() < 8 and not self._dragging:
            return
        self._dragging = True
        outside = not (-22 <= e.pos().y() <= self.height() + 22) or not (-40 <= e.pos().x() <= self.width() + 40)
        if outside and self.payload(self._press) is not None:
            self._start_drag(self._press)
            return
        # reorder inside the strip
        j = self.tabAt(QPoint(e.pos().x(), self.height() // 2))
        if j >= 0 and j != self._press:
            self.moveTab(self._press, j)
            self._press = j

    def leaveEvent(self, e):
        self._hover, self._hover_close = -1, False
        self.update()

    def mouseReleaseEvent(self, e):
        i, was_close, self._press, self._dragging = self._press, self._press_close, -1, False
        self._press_close = False
        if e.button() == Qt.LeftButton and was_close and i >= 0:
            rects = self._rects()
            if i < len(rects) and self._close_rect(rects[i]).contains(e.pos()):
                self.closeRequested.emit(i)

    def mouseDoubleClickEvent(self, e):
        pass

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            i = self.tabAt(e.pos())
            if i >= 0:
                tip = self._tabs[i].tip or self._tabs[i].text
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    # ------------------------------------------------------------------ drag out / in
    _source = None                       # the strip a drag started in (this process)

    def _start_drag(self, i):
        loc = self.payload(i)
        r = self._rects()[i]
        pm = QPixmap(r.size())
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing, True)
        self._draw_tab(q, QRect(0, 0, r.width(), r.height()), self._tabs[i], True, False, False)
        q.end()
        mime = QMimeData()
        mime.setData(TAB_MIME, loc.encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(r.width() // 2, r.height() // 2))
        self._press, self._dragging, self._press_close = -1, False, False
        TabStrip._source = self
        try:
            result = drag.exec_(Qt.MoveAction | Qt.CopyAction, Qt.MoveAction)
        finally:
            TabStrip._source = None
        self._drop_at = -1
        self.update()
        if result == Qt.MoveAction:
            self.closeRequested.emit(i)            # it lives in the other window now
        elif result == Qt.IgnoreAction:
            self.detachRequested.emit(i)           # nobody took it: open it in a window of its own

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(TAB_MIME):
            e.setDropAction(Qt.CopyAction if TabStrip._source is self else Qt.MoveAction)
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not e.mimeData().hasFormat(TAB_MIME):
            e.ignore()
            return
        self._drop_at = self._slot(e.pos())
        self.update()
        e.setDropAction(Qt.CopyAction if TabStrip._source is self else Qt.MoveAction)
        e.accept()

    def dragLeaveEvent(self, e):
        self._drop_at = -1
        self.update()

    def _slot(self, pos):
        rects = self._rects()
        for k, r in enumerate(rects):
            if pos.x() < r.center().x():
                return k
        return len(rects)

    def dropEvent(self, e):
        self._drop_at = -1
        self.update()
        if not e.mimeData().hasFormat(TAB_MIME):
            e.ignore()
            return
        if TabStrip._source is self:                    # same strip: a plain reorder was already done while moving
            e.setDropAction(Qt.CopyAction)
            e.accept()
            return
        loc = bytes(e.mimeData().data(TAB_MIME)).decode("utf-8")
        e.setDropAction(Qt.MoveAction)
        e.accept()
        self.tabDropped.emit(loc)
