"""Look of the app: Windows 11 / GNOME 44 shapes on ORIZON's palette.

Colours, the 8 px menu radius, the 6 px highlight pill and the outline glyph set (24 px grid, stroke 1.6) come from
the orizon-os repository (tools/orizon-style, tools/menu-icons, kde/icons/ORIZON-*).
"""
import os

from PyQt5.QtCore import Qt, QSize, QStandardPaths
from PyQt5.QtGui import QColor, QIcon, QPalette
from PyQt5.QtWidgets import QApplication, QMenu

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "orizon-files")

TEMPLATE_STROKE = "#e6edf3"      # the colour the shipped glyphs are drawn in

MENU_RADIUS = 8                  # orizonstyle.cpp: kRadius
PILL_RADIUS = 6                  # orizonstyle.cpp: kPill


def rgba(c, a):
    c = QColor(c)
    return "rgba(%d,%d,%d,%d)" % (c.red(), c.green(), c.blue(), a)


def compositing_available():
    """Translucent, rounded windows need a compositor; without one the app falls back to the system title bar."""
    app = QApplication.instance()
    name = app.platformName() if app else ""
    if name == "xcb":
        try:
            from PyQt5.QtX11Extras import QX11Info
            return bool(QX11Info.isCompositingManagerRunning())
        except Exception:
            return True
    return True


class Theme:
    def __init__(self, mode="auto"):
        pal = QApplication.palette()
        if mode == "dark":
            dark = True
        elif mode == "light":
            dark = False
        else:
            dark = pal.color(QPalette.Window).lightness() < 128
        self.dark = dark
        self.mode = mode
        acc = QColor(pal.color(QPalette.Highlight))
        if not acc.isValid() or acc.saturation() < 50 or acc.lightness() < 40 or acc.lightness() > 200:
            acc = QColor("#2f81f7") if dark else QColor("#0969da")
        self.accent = acc
        if dark:
            # neutral graphite: #232426 is the shade from the reference screenshot (window surface)
            self.c = dict(
                strip="#18191b", bar="#232426", base="#1b1c1e", side="#232426",
                text="#e8e9ea", muted="#9b9ea3", disabled="#6f7378",
                border=rgba("#ffffff", 26), hover=rgba("#ffffff", 16), press=rgba("#ffffff", 26),
                field="#1a1b1d", menubg=rgba("#2a2b2e", 247), danger="#ff7b72",
                scroll=rgba("#ffffff", 60), scrollhi=rgba("#ffffff", 100), card_border=rgba("#ffffff", 22),
                tabsel="#232426",
            )
        else:
            self.c = dict(
                strip="#e7ebf0", bar="#f6f8fa", base="#ffffff", side="#f6f8fa",
                text="#1f2328", muted="#656d76", disabled="#8c959f",
                border=rgba("#000000", 31), hover=rgba("#000000", 13), press=rgba("#000000", 24),
                field="#ffffff", menubg=rgba("#ffffff", 247), danger="#cf222e",
                scroll=rgba("#000000", 50), scrollhi=rgba("#000000", 90), card_border=rgba("#000000", 26),
                tabsel="#f6f8fa",
            )
        self.c["accent"] = self.accent.name()
        self.c["accentbg"] = rgba(self.accent, 72 if dark else 56)
        self.c["accenthi"] = rgba(self.accent, 105 if dark else 84)
        self.c["accenttext"] = "#ffffff"
        self.text = QColor(self.c["text"])
        self.muted = QColor(self.c["muted"])
        self.dir = os.path.join(CACHE, "icons-%s-%s" % ("dark" if dark else "light", self.accent.name()[1:]))
        os.makedirs(self.dir, exist_ok=True)
        self._icons = {}
        self._write_extra_glyphs()

    def mix(self, a, b, t):
        """Colour between a and b (t = 0 -> a, t = 1 -> b) as a QColor; both are '#rrggbb' strings or QColors."""
        ca, cb = QColor(a), QColor(b)
        return QColor(int(ca.red() + (cb.red() - ca.red()) * t), int(ca.green() + (cb.green() - ca.green()) * t),
                      int(ca.blue() + (cb.blue() - ca.blue()) * t))

    def palette(self):
        """A QPalette in the theme's colours: used when the theme is forced, so that system-drawn parts (menus) match."""
        p = QPalette()
        col = lambda k: QColor(self.c[k])
        p.setColor(QPalette.Window, col("bar"))
        p.setColor(QPalette.WindowText, col("text"))
        p.setColor(QPalette.Base, col("field"))
        p.setColor(QPalette.AlternateBase, col("bar"))
        p.setColor(QPalette.Text, col("text"))
        p.setColor(QPalette.Button, col("bar"))
        p.setColor(QPalette.ButtonText, col("text"))
        p.setColor(QPalette.ToolTipBase, col("bar"))
        p.setColor(QPalette.ToolTipText, col("text"))
        p.setColor(QPalette.Highlight, self.accent)
        p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        p.setColor(QPalette.Link, self.accent)
        p.setColor(QPalette.PlaceholderText, col("muted"))
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(QPalette.Disabled, role, col("disabled"))
        return p

    # ----- glyphs -----
    def glyph_path(self, name, color=None):
        """Path of the glyph recoloured to the theme's text colour (or `color`), written to the cache once."""
        color = QColor(color or self.text).name()
        out = os.path.join(self.dir, "%s_%s.svg" % (name, color[1:]))
        if not os.path.exists(out):
            src = os.path.join(ASSETS, "icons", name + ".svg")
            if not os.path.exists(src):
                src = os.path.join(ASSETS, "icons", "of-file.svg")
            with open(src, encoding="utf-8") as f:
                svg = f.read()
            svg = svg.replace('stroke="%s"' % TEMPLATE_STROKE, 'stroke="%s"' % color)
            with open(out, "w", encoding="utf-8") as f:
                f.write(svg)
        return out

    def icon(self, name, color=None):
        key = (name, QColor(color).name() if color else "")
        ic = self._icons.get(key)
        if ic is None:
            ic = QIcon(self.glyph_path(name, color))
            self._icons[key] = ic
        return ic

    def url(self, name, color=None):
        return self.glyph_path(name, color).replace("\\", "/")

    def _write_extra_glyphs(self):
        acc = self.accent.name()
        files = {
            "cb-off.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"><rect x="1.5" y="1.5" width="15" height="15" rx="4" fill="none" stroke="%s" stroke-opacity=".6" stroke-width="1.3"/></svg>' % self.c["muted"],
            "cb-on.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"><rect x="1" y="1" width="16" height="16" rx="4.5" fill="%s"/><path d="M5 9.4 7.8 12.2 13 6.2" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>' % acc,
            "rb-off.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"><circle cx="9" cy="9" r="7.5" fill="none" stroke="%s" stroke-opacity=".6" stroke-width="1.3"/></svg>' % self.c["muted"],
            "rb-on.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"><circle cx="9" cy="9" r="8" fill="%s"/><circle cx="9" cy="9" r="3.2" fill="#fff"/></svg>' % acc,
        }
        for n, s in files.items():
            p = os.path.join(self.dir, n)
            if not os.path.exists(p):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(s)

    # ----- stylesheet -----
    def qss(self):
        t = dict(self.c)
        t["chev"] = self.url("of-chevron-down")
        t["chevup"] = self.url("of-chevron-up")
        t["cboff"] = os.path.join(self.dir, "cb-off.svg")
        t["cbon"] = os.path.join(self.dir, "cb-on.svg")
        t["rboff"] = os.path.join(self.dir, "rb-off.svg")
        t["rbon"] = os.path.join(self.dir, "rb-on.svg")
        t["mr"] = str(MENU_RADIUS)
        t["pr"] = str(PILL_RADIUS)
        s = QSS
        for k, v in t.items():
            s = s.replace("@%s@" % k, v)
        return s


QSS = r"""
* { outline: 0; }
/* Colours are set for the window and the dialogs only: pop-up menus keep the system look. */
#Shell, #Shell QWidget, QDialog, QDialog QWidget { color: @text@; selection-background-color: @accent@; selection-color: #ffffff; }
#Shell QWidget:disabled, QDialog QWidget:disabled { color: @disabled@; }

#Shell { background: @strip@; border: 1px solid @border@; border-radius: 10px; }
#Shell[max="true"] { border-radius: 0; border: none; }
#TitleStrip { background: transparent; }
#Bar { background: @bar@; }
#Body { background: @bar@; }
#Card { background: @base@; border: 1px solid @card_border@; border-radius: 8px; }
#Sidebar { background: transparent; border: none; }
#StatusBar { background: @bar@; }
#StatusBar[max="false"] { border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }
#StatusBar QLabel { color: @muted@; padding: 0 4px; }
#DetailsPane { background: @bar@; border-left: 1px solid @card_border@; }
#DetailsPane QLabel#dpName { font-weight: 600; }
#DetailsPane QLabel#dpKey { color: @muted@; }
#Empty { color: @muted@; background: transparent; }

QToolTip { background: @menubg@; color: @text@; border: 1px solid @border@; border-radius: 6px; padding: 4px 8px; }

/* ---- buttons ---- */
QToolButton { background: transparent; border: none; border-radius: @pr@px; padding: 5px 8px; color: @text@; }
QToolButton:hover { background: @hover@; }
QToolButton:pressed { background: @press@; }
QToolButton:checked { background: @accentbg@; }
QToolButton:disabled { background: transparent; }
QToolButton::menu-indicator { image: none; width: 0; }
QToolButton#Caption { border-radius: 0; padding: 0; min-width: 46px; max-width: 46px; min-height: 34px; max-height: 34px; }
QToolButton#CaptionClose:hover { background: #c42b1c; }
QToolButton#TabClose { padding: 0; border-radius: 10px; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; }
QToolButton#TabClose:hover { background: @press@; }
QToolButton#CaptionClose[max="false"] { border-top-right-radius: 9px; }
QToolButton#Nav { padding: 6px; border-radius: 8px; }
QToolButton#NewTab { padding: 5px; border-radius: 8px; margin-top: 6px; }

QPushButton { background: @hover@; border: 1px solid @border@; border-radius: @pr@px; padding: 6px 18px; min-width: 64px; }
QPushButton:hover { background: @press@; }
QPushButton:default { background: @accent@; color: #ffffff; border: 1px solid transparent; }
QPushButton:default:hover { background: @accent@; }
QPushButton:disabled { color: @disabled@; }

/* ---- inputs ---- */
QLineEdit, QPlainTextEdit, QTextEdit { background: @field@; border: 1px solid @border@; border-bottom: 1px solid @muted@;
    border-radius: @pr@px; padding: 5px 10px; }
QLineEdit:focus { border: 1px solid @border@; border-bottom: 2px solid @accent@; }
QLineEdit#Search { padding-left: 8px; }
QComboBox { background: @hover@; border: 1px solid @border@; border-radius: @pr@px; padding: 5px 10px; min-width: 110px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url(@chev@); width: 14px; height: 14px; }
QComboBox QAbstractItemView { background: @menubg@; border: 1px solid @border@; border-radius: @pr@px; padding: 4px;
    selection-background-color: @accentbg@; selection-color: @text@; outline: 0; }
QCheckBox, QRadioButton { spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; }
QCheckBox::indicator:unchecked { image: url(@cboff@); }
QCheckBox::indicator:checked { image: url(@cbon@); }
QRadioButton::indicator { width: 18px; height: 18px; }
QRadioButton::indicator:unchecked { image: url(@rboff@); }
QRadioButton::indicator:checked { image: url(@rbon@); }
QProgressBar { background: @hover@; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { background: @accent@; border-radius: 3px; }
QDialog, QMessageBox { background: @bar@; }
QDialog#DiskDialog { background: @bar@; }
#DlgFrame { background: @bar@; border: 1px solid @border@; }
#DlgTitle { background: @strip@; }
#DlgTitleText { color: @text@; font-weight: 600; }
QGroupBox { border: 1px solid @border@; border-radius: 8px; margin-top: 14px; padding: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: @muted@; }
QFrame[frameShape="4"], QFrame#HLine { background: @border@; max-height: 1px; border: none; }
QFrame#VLine { background: @border@; max-width: 1px; min-width: 1px; border: none; }

/* ---- tabs in the title strip ---- */
QTabBar { background: transparent; qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: @muted@; height: 34px; min-width: 120px; max-width: 220px; padding: 0 10px 0 12px;
    margin: 8px 1px 0 1px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
QTabBar::tab:hover { background: @hover@; }
QTabBar::tab:selected { background: @tabsel@; color: @text@; }

/* ---- lists ---- */
QListView, QTreeView, QTreeWidget { background: transparent; border: none; alternate-background-color: transparent; }
QTreeView::item { height: 32px; border: none; padding-left: 2px; }
QTreeView::item:hover { background: @hover@; }
QTreeView::item:selected { background: @accentbg@; color: @text@; }
QTreeView::item:selected:hover { background: @accenthi@; }
QTreeView::branch { background: transparent; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: @muted@; border: none; border-right: 1px solid @border@; padding: 6px 10px; }
QHeaderView::section:hover { background: @hover@; }
QHeaderView::down-arrow { image: url(@chev@); width: 12px; height: 12px; }
QHeaderView::up-arrow { image: url(@chevup@); width: 12px; height: 12px; }
QTableCornerButton::section { background: transparent; border: none; }
QSplitter::handle { background: transparent; }
#AddrBar { background: @field@; border: 1px solid @border@; border-radius: 8px; }
#AddrBar QLineEdit { border: none; background: transparent; padding: 5px 10px; }
#AddrBar QToolButton { border-radius: 6px; }
#SearchBox { background: @field@; border: 1px solid @border@; border-radius: 8px; }
#SearchBox QLineEdit { border: none; background: transparent; padding: 5px 4px; }
QToolButton#Cmd { padding: 6px 10px; border-radius: 8px; }
QToolButton#Cmd[labeled="true"] { padding: 6px 12px; }
#CmdBar { background: @bar@; }
QFrame#Toast { background: @menubg@; border: 1px solid @border@; border-radius: 8px; }

/* ---- scroll bars ---- */
QScrollBar:vertical { background: transparent; width: 14px; margin: 2px 0; }
QScrollBar::handle:vertical { background: @scroll@; border-radius: 3px; min-height: 36px; margin: 0 4px; }
QScrollBar::handle:vertical:hover { background: @scrollhi@; margin: 0 3px; }
QScrollBar:horizontal { background: transparent; height: 14px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: @scroll@; border-radius: 3px; min-width: 36px; margin: 4px 0; }
QScrollBar::handle:horizontal:hover { background: @scrollhi@; margin: 3px 0; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---- settings tab ---- */
#SettingsPage { background: @bar@; }
#SettingsPage[max="false"] { border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }
#SettingsPage QScrollArea, #SettingsBody { background: transparent; border: none; }
#SetCard { background: @base@; border: 1px solid @card_border@; border-radius: 10px; }
QLabel#setPageTitle { font-size: 20px; font-weight: 600; }
QLabel#setTitle { font-weight: 600; }
QLabel#setHint { color: @muted@; }



QFrame#Banner { background: @accentbg@; border: 1px solid @accent@; border-radius: 8px; }
"""


def make_menu(parent=None, title=None):
    """A plain QMenu: drawn by the system style (Breeze / the ORIZON style), not by this app's style sheet."""
    m = QMenu(parent)
    if title:
        m.setTitle(title)
    return m


_FOLDER_ICONS = {}


def folder_icon(kind="folder"):
    """The bundled folder icon: folder | folder-home | folder-desktop | folder-documents | folder-downloads |
    folder-pictures | folder-music | folder-videos | folder-public | folder-templates."""
    ic = _FOLDER_ICONS.get(kind)
    if ic is None:
        p = os.path.join(ASSETS, "folders", kind + ".svg")
        if not os.path.exists(p):
            p = os.path.join(ASSETS, "folders", "folder.svg")
        ic = QIcon(p)
        _FOLDER_ICONS[kind] = ic
    return ic
