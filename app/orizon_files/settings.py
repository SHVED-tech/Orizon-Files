"""The Settings tab: appearance, file behaviour, window — shown inside the app (not in a pop-up window)."""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)

from . import util
from .i18n import _

VERSION = "1.0"


class SettingsPage(QWidget):
    changed = pyqtSignal(str)            # config key that changed
    restartRequested = pyqtSignal()

    def __init__(self, cfg, theme, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsPage")
        self.cfg, self.theme = cfg, theme
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("SettingsBody")
        scroll.setWidget(body)
        col = QVBoxLayout(body)
        col.setContentsMargins(40, 24, 40, 32)
        col.setSpacing(14)

        title = QLabel(_("Settings"), body)
        title.setObjectName("setPageTitle")
        col.addWidget(title)

        self.banner = QFrame(body)
        self.banner.setObjectName("Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 8, 8, 8)
        bl.addWidget(QLabel(_("Restart Files to apply the changes."), self.banner), 1)
        rb = QPushButton(_("Restart"), self.banner)
        rb.clicked.connect(self.restartRequested)
        bl.addWidget(rb)
        self.banner.hide()
        col.addWidget(self.banner)

        # ---- appearance
        card, v = self._card(_("Appearance"), body)
        row = QHBoxLayout()
        row.addWidget(QLabel(_("Theme") + ":", card))
        self.theme_box = QComboBox(card)
        for key, label in (("auto", _("System")), ("light", _("Light")), ("dark", _("Dark"))):
            self.theme_box.addItem(label, key)
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(cfg["theme"])))
        self.theme_box.currentIndexChanged.connect(lambda _i: self._set("theme", self.theme_box.currentData(), True))
        row.addWidget(self.theme_box)
        row.addStretch(1)
        v.addLayout(row)
        col.addWidget(card)

        # ---- files
        card, v = self._card(_("Files"), body)
        row = QHBoxLayout()
        row.addWidget(QLabel(_("Main screen") + ":", card))
        self.start_box = QComboBox(card)
        for key, label in (("home", _("Home folder")), ("computer", _("This PC"))):
            self.start_box.addItem(label, key)
        self.start_box.setCurrentIndex(max(0, self.start_box.findData(cfg["start"])))
        self.start_box.currentIndexChanged.connect(lambda _i: self._set("start", self.start_box.currentData(), False))
        row.addWidget(self.start_box)
        row.addStretch(1)
        v.addLayout(row)
        self._check(v, card, "thumbnails", _("Show image thumbnails"))
        self._check(v, card, "show_hidden", _("Show hidden files"))
        self._check(v, card, "confirm_delete", _("Confirm before deleting permanently"))
        row = QHBoxLayout()
        row.addWidget(QLabel(_("Default view") + ":", card))
        self.view_box = QComboBox(card)
        for key, label in (("icons", _("Icons")), ("list", _("List")), ("details", _("Details"))):
            self.view_box.addItem(label, key)
        self.view_box.setCurrentIndex(max(0, self.view_box.findData(cfg["view"])))
        self.view_box.currentIndexChanged.connect(lambda _i: self._set("view", self.view_box.currentData(), False))
        row.addWidget(self.view_box)
        row.addStretch(1)
        v.addLayout(row)
        col.addWidget(card)

        # ---- window
        card, v = self._card(_("Window"), body)
        self._check(v, card, "native_titlebar", _("System title bar (restart required)"), restart=True)
        col.addWidget(card)

        # ---- about
        card, v = self._card(_("About"), body)
        for text in ("%s: %s" % (_("Version"), VERSION),
                     '%s: <a href="https://freesof.ru">freesof.ru</a>' % _("Website"),
                     "powered by FreeSOF"):
            lb = QLabel(text, card)
            lb.setTextFormat(Qt.RichText)
            lb.setOpenExternalLinks(True)
            v.addWidget(lb)
        col.addWidget(card)
        col.addStretch(1)

    # ------------------------------------------------------------------ pieces
    def _card(self, title, parent):
        card = QFrame(parent)
        card.setObjectName("SetCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 14, 18, 16)
        v.setSpacing(8)
        v.addWidget(self._title(title, card))
        return card, v

    @staticmethod
    def _title(text, parent):
        t = QLabel(text, parent)
        t.setObjectName("setTitle")
        return t

    def _check(self, layout, parent, key, text, restart=False):
        cb = QCheckBox(text, parent)
        cb.setChecked(bool(self.cfg[key]))
        cb.toggled.connect(lambda on, k=key, r=restart: self._set(k, bool(on), r))
        layout.addWidget(cb)

    def _set(self, key, value, restart):
        if self.cfg[key] == value:
            return
        self.cfg[key] = value
        self.cfg.save()
        if restart:
            self.banner.show()
        self.changed.emit(key)
