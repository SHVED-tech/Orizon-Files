"""Dialogs: progress, name conflict, confirmations, properties, options, application chooser."""
import grp
import os
import pwd
import stat
import time

from PyQt5.QtCore import QDateTime, QLocale, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
                             QPushButton, QTabWidget, QVBoxLayout, QWidget)

from . import util
from .i18n import _, plural_items


def info_box(parent, title, text, detail=""):
    m = QMessageBox(QMessageBox.Warning, title, text, QMessageBox.Ok, parent)
    if detail:
        m.setDetailedText(detail)
    m.exec_()


def confirm(parent, title, text, ok_text, danger=False):
    m = QMessageBox(QMessageBox.Question, title, text, QMessageBox.NoButton, parent)
    ok = m.addButton(ok_text, QMessageBox.AcceptRole)
    m.addButton(_("Cancel"), QMessageBox.RejectRole)
    m.setDefaultButton(ok)
    m.exec_()
    return m.clickedButton() is ok


# ---------------------------------------------------------------- progress
class ProgressDialog(QDialog):
    def __init__(self, worker, title, parent=None):
        super().__init__(parent)
        self.worker = worker
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        self.head = QLabel(title, self)
        f = self.head.font()
        f.setBold(True)
        self.head.setFont(f)
        lay.addWidget(self.head)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 1000)
        lay.addWidget(self.bar)
        self.line = QLabel("", self)
        self.line.setObjectName("dpKey")
        lay.addWidget(self.line)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton(_("Cancel"), self)
        cancel.clicked.connect(self._cancel)
        row.addWidget(cancel)
        lay.addLayout(row)
        self._t0 = time.time()
        worker.progress.connect(self._on_progress)

    def _cancel(self):
        self.worker.cancel()
        self.close()

    def _on_progress(self, done, total, name):
        self.bar.setValue(int(1000 * done / max(1, total)))
        self.line.setText(name)


class ConflictDialog(QDialog):
    def __init__(self, src, dst, is_dir, parent=None):
        super().__init__(parent)
        self.choice = "cancel"
        self.setWindowTitle(_("File already exists"))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        name = os.path.basename(dst)
        txt = (_("A folder named “{name}” already exists in this location.") if is_dir
               else _("A file named “{name}” already exists in this location.")).format(name=name)
        h = QLabel(txt, self)
        h.setWordWrap(True)
        f = h.font()
        f.setBold(True)
        h.setFont(f)
        lay.addWidget(h)
        lay.addWidget(self._info(_("Existing"), dst))
        lay.addWidget(self._info(_("Incoming"), src))
        q = QLabel(_("Replace the existing one, skip it, or keep both?"), self)
        q.setObjectName("dpKey")
        lay.addWidget(q)
        self.all = QCheckBox(_("Apply to all"), self)
        lay.addWidget(self.all)
        row = QHBoxLayout()
        row.addStretch(1)
        for key, label in (("skip", _("Skip")), ("keep", _("Keep both")), ("replace", _("Merge") if is_dir else _("Replace"))):
            b = QPushButton(label, self)
            b.clicked.connect(lambda _c=False, k=key: self._done(k))
            if key == "replace":
                b.setDefault(True)
            row.addWidget(b)
        lay.addLayout(row)

    def _info(self, title, path):
        try:
            st = os.stat(path)
            size = "" if os.path.isdir(path) else util.human_size(st.st_size) + "   "
            when = QLocale.system().toString(QDateTime.fromSecsSinceEpoch(int(st.st_mtime)), QLocale.ShortFormat)
        except OSError:
            size, when = "", ""
        lab = QLabel("<b>%s</b><br>%s<br><span style='opacity:.7'>%s%s</span>" % (title, path, size, when), self)
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.RichText)
        return lab

    def _done(self, key):
        self.choice = key
        self.accept()

    def apply_all(self):
        return self.all.isChecked()

    def reject(self):
        self.choice = "cancel"
        super().reject()


# ---------------------------------------------------------------- properties
class _SizeThread(QThread):
    update = pyqtSignal(int, int, int)       # bytes, files, folders

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = paths
        self.stop = False

    def run(self):
        size = files = folders = 0
        last = 0.0
        for p in self.paths:
            if self.stop:
                return
            try:
                if os.path.islink(p) or not os.path.isdir(p):
                    size += os.lstat(p).st_size
                    files += 1
                    continue
            except OSError:
                continue
            folders += 1
            for root, dirs, fs in os.walk(p):
                if self.stop:
                    return
                folders += len(dirs)
                for f in fs:
                    try:
                        size += os.lstat(os.path.join(root, f)).st_size
                        files += 1
                    except OSError:
                        pass
                if time.time() - last > 0.2:
                    self.update.emit(size, files, folders)
                    last = time.time()
        self.update.emit(size, files, folders)


class PropertiesDialog(QDialog):
    def __init__(self, paths, theme, icon_for, parent=None):
        super().__init__(parent)
        self.paths = paths
        self.theme = theme
        self.setWindowTitle(_("Properties"))
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        tabs = QTabWidget(self)
        lay.addWidget(tabs)
        general = QWidget()
        g = QVBoxLayout(general)
        g.setContentsMargins(6, 14, 6, 6)
        head = QHBoxLayout()
        pic = QLabel(general)
        if len(paths) == 1:
            ic = icon_for(paths[0])
            if isinstance(ic, QIcon) and not ic.isNull():
                pic.setPixmap(ic.pixmap(QSize(56, 56)))
            nm = os.path.basename(paths[0].rstrip("/")) or paths[0]
        else:
            pic.setPixmap(theme.icon("of-file").pixmap(QSize(48, 48)))
            nm = _("{n} items selected").format(n=len(paths))
        head.addWidget(pic)
        title = QLabel(nm, general)
        f = title.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.15)
        title.setFont(f)
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        head.addWidget(title, 1)
        g.addLayout(head)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._size = QLabel(_("Calculating…"), general)
        self._contents = QLabel("", general)
        p0 = paths[0]
        try:
            st = os.lstat(p0)
        except OSError:
            st = None
        if len(paths) == 1 and st:
            mt = util.mime_of(p0)
            isdir = os.path.isdir(p0) and not os.path.islink(p0)
            form.addRow(_("Type") + ":", self._sel(_("Folder") if isdir else "%s (%s)" % (mt.comment() or mt.name(), mt.name())))
            if os.path.islink(p0):
                form.addRow(_("Link target") + ":", self._sel(os.readlink(p0)))
            if not isdir:
                app = util.default_app_name(p0)
                if app:
                    form.addRow(_("Opens with") + ":", self._sel(app))
            form.addRow(_("Location") + ":", self._sel(os.path.dirname(p0)))
        else:
            form.addRow(_("Location") + ":", self._sel(os.path.dirname(p0)))
        form.addRow(_("Size") + ":", self._size)
        form.addRow(_("Contents") + ":", self._contents)
        if len(paths) == 1 and st:
            loc = QLocale.system()
            fmt = lambda t: loc.toString(QDateTime.fromSecsSinceEpoch(int(t)), QLocale.LongFormat)
            form.addRow(_("Modified") + ":", self._sel(fmt(st.st_mtime)))
            form.addRow(_("Accessed") + ":", self._sel(fmt(st.st_atime)))
        g.addLayout(form)
        g.addStretch(1)
        tabs.addTab(general, _("General"))
        self._perm_boxes = []
        if len(paths) == 1 and st and not os.path.islink(p0):
            tabs.addTab(self._perm_tab(p0, st), _("Permissions"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        bb.button(QDialogButtonBox.Ok).setText(_("OK"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self._apply)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._thread = _SizeThread(paths, self)
        self._thread.update.connect(self._on_size)
        self._thread.start()

    def _sel(self, text):
        l = QLabel(text, self)
        l.setWordWrap(True)
        l.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return l

    def _on_size(self, size, files, folders):
        self._size.setText("%s (%s)" % (util.human_size(size), _("{n} byte").format(n=QLocale.system().toString(size))))
        self._contents.setText(_("{files} files, {folders} folders").format(files=files, folders=folders))

    def _perm_tab(self, path, st):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 14, 6, 6)
        try:
            owner = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            owner = str(st.st_uid)
        try:
            group = grp.getgrgid(st.st_gid).gr_name
        except KeyError:
            group = str(st.st_gid)
        info = QLabel("%s: %s    %s: %s" % (_("Owner"), owner, _("Group"), group), w)
        v.addWidget(info)
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        for c, t in enumerate((_("Read"), _("Write"), _("Execute"))):
            grid.addWidget(QLabel(t, w), 0, c + 1)
        bits = [(stat.S_IRUSR, stat.S_IWUSR, stat.S_IXUSR), (stat.S_IRGRP, stat.S_IWGRP, stat.S_IXGRP),
                (stat.S_IROTH, stat.S_IWOTH, stat.S_IXOTH)]
        for r, (label, trio) in enumerate(zip((_("Owner"), _("Group"), _("Others")), bits)):
            grid.addWidget(QLabel(label, w), r + 1, 0)
            for c, bit in enumerate(trio):
                cb = QCheckBox(w)
                cb.setChecked(bool(st.st_mode & bit))
                cb.setEnabled(os.access(path, os.W_OK) and st.st_uid == os.getuid())
                grid.addWidget(cb, r + 1, c + 1)
                self._perm_boxes.append((cb, bit))
        v.addLayout(grid)
        v.addStretch(1)
        self._perm_path = path
        self._perm_mode = stat.S_IMODE(st.st_mode)
        return w

    def _apply(self):
        if self._perm_boxes:
            mode = self._perm_mode & ~0o777
            for cb, bit in self._perm_boxes:
                if cb.isChecked():
                    mode |= bit
            if mode != self._perm_mode:
                try:
                    os.chmod(self._perm_path, mode)
                except OSError as e:
                    info_box(self, _("Error"), str(e))
        self.accept()

    def done(self, r):
        self._thread.stop = True
        self._thread.wait(500)
        super().done(r)


# ---------------------------------------------------------------- drive properties
class UsageRing(QWidget):
    """A ring showing how much of a drive is used."""

    def __init__(self, frac, theme, parent=None):
        super().__init__(parent)
        self.frac, self.theme = max(0.0, min(1.0, frac)), theme
        self.setFixedSize(112, 112)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(9, 9, -9, -9)
        pen = QPen(QColor(255, 255, 255, 36) if self.theme.dark else QColor(0, 0, 0, 30), 12)
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(self.theme.c["danger"] if self.frac > 0.9 else self.theme.accent))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        if self.frac > 0:
            p.drawArc(r, 90 * 16, -int(360 * 16 * max(self.frac, 0.01)))
        p.setPen(self.theme.text)
        f = p.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setBold(True)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, "%d%%" % round(self.frac * 100))


class DiskPropertiesDialog(QDialog):
    """Properties of a drive or partition: capacity, file system, mount, device and hardware details."""
    KINDS = {"part": "Partition", "disk": "Disk", "loop": "Loop device", "crypt": "Encrypted volume", "lvm": "LVM volume",
             "rom": "Optical drive", "raid1": "RAID", "md": "RAID"}
    BUS = {"usb": "USB", "sata": "SATA", "nvme": "NVMe", "ata": "ATA", "sas": "SAS", "mmc": "SD / MMC", "scsi": "SCSI"}

    def __init__(self, info, name, icon, theme, parent=None):
        super().__init__(parent)
        title = "%s — %s" % (name, _("Properties"))
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        # our own frame instead of the desktop's title bar: a thin border, a title row with a close button
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setObjectName("DiskDialog")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        frame = QFrame(self)
        frame.setObjectName("DlgFrame")
        root.addWidget(frame)
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._title_bar(title, icon, theme, frame))
        body = QWidget(frame)
        outer.addWidget(body, 1)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(18, 6, 18, 14)
        tabs = QTabWidget(body)
        lay.addWidget(tabs)

        gen = QWidget()
        g = QVBoxLayout(gen)
        g.setContentsMargins(6, 14, 6, 6)
        g.setSpacing(12)
        head = QHBoxLayout()
        pic = QLabel(gen)
        if isinstance(icon, QIcon) and not icon.isNull():
            pic.setPixmap(icon.pixmap(QSize(48, 48)))
        head.addWidget(pic)
        box = QVBoxLayout()
        t = QLabel(name, gen)
        f = t.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.15)
        t.setFont(f)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(t)
        sub = [x for x in (info["fs"], info["device"]) if x]
        s = QLabel("  ·  ".join(sub), gen)
        s.setObjectName("dpKey")
        box.addWidget(s)
        head.addLayout(box, 1)
        g.addLayout(head)

        total, free = info["total"], info["free"]
        if info["mounted"] and total:
            used = max(0, total - free)
            row = QHBoxLayout()
            row.setSpacing(20)
            row.addWidget(UsageRing(used / float(total), theme, gen))
            legend = QFormLayout()
            legend.setVerticalSpacing(8)
            legend.addRow(_("Used") + ":", self._sel(self._size_text(used), gen))
            legend.addRow(_("Free") + ":", self._sel(self._size_text(free), gen))
            legend.addRow(_("Capacity") + ":", self._sel(self._size_text(total), gen))
            row.addLayout(legend, 1)
            g.addLayout(row)
        elif not info["mounted"]:
            n = QLabel(_("Not mounted"), gen)
            n.setObjectName("dpKey")
            g.addWidget(n)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._rows(form, gen, (
            (_("Mount point"), info["path"]), (_("File system"), info["fs"]), (_("Label"), info["label"]),
            (_("UUID"), info["uuid"]), (_("Read only"), _("Yes") if info["readonly"] else (_("No") if info["mounted"] else "")),
            (_("Mount options"), info["mount_opts"]), (_("Block size"), "%d B" % info["block"] if info["block"] else "")))
        g.addLayout(form)
        g.addStretch(1)
        tabs.addTab(gen, _("General"))

        hw = QWidget()
        h = QVBoxLayout(hw)
        h.setContentsMargins(6, 14, 6, 6)
        form2 = QFormLayout()
        form2.setHorizontalSpacing(16)
        form2.setVerticalSpacing(8)
        form2.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        kind = _(self.KINDS[info["devtype"]]) if info["devtype"] in self.KINDS else info["devtype"]
        if info["rotational"] is None:
            media = ""
        else:
            media = _("Hard disk (HDD)") if info["rotational"] else _("Solid state (SSD / flash)")
        self._rows(form2, hw, (
            (_("Device"), info["device"]), (_("Type"), kind), (_("Parent disk"), info["disk"] if info["disk"] != info["device"] else ""),
            (_("Model"), info["model"]), (_("Vendor"), info["vendor"]), (_("Serial number"), info["serial"]),
            (_("Interface"), self.BUS.get(info["transport"], info["transport"].upper())), (_("Drive type"), media),
            (_("Removable"), _("Yes") if info["removable"] else _("No")),
            (_("Device size"), self._size_text(info["dev_size"]) if info["dev_size"] else ""),
            (_("Partition table"), info["pttype"]), (_("Partition name"), info["partlabel"]),
            (_("Partition type"), info["parttype"]), (_("PARTUUID"), info["partuuid"])))
        h.addLayout(form2)
        h.addStretch(1)
        tabs.addTab(hw, _("Hardware"))

        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton(_("Close"), body)
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    def _title_bar(self, title, icon, theme, parent):
        from .widgets import DragArea, caption_button
        bar = QWidget(parent)
        bar.setObjectName("DlgTitle")
        bar.setFixedHeight(40)
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 0, 0, 0)
        h.setSpacing(8)
        if isinstance(icon, QIcon) and not icon.isNull():
            pic = QLabel(bar)
            pic.setPixmap(icon.pixmap(QSize(18, 18)))
            h.addWidget(pic)
        lb = QLabel(title, bar)
        lb.setObjectName("DlgTitleText")
        h.addWidget(lb)
        drag = DragArea(bar)
        drag.setAcceptDrops(False)
        h.addWidget(drag, 1)
        x = caption_button(theme, "cap-close", _("Close"), "CaptionClose")
        x.setStyleSheet("QToolButton{border-radius:0;padding:0;min-width:46px;max-width:46px;min-height:40px;max-height:40px;}"
                        "QToolButton:hover{background:#c42b1c;}")
        x.clicked.connect(self.reject)
        h.addWidget(x)
        return bar

    @staticmethod
    def _size_text(n):
        return "%s (%s)" % (util.human_size(n), _("{n} byte").format(n=QLocale.system().toString(int(n))))

    @staticmethod
    def _sel(text, parent):
        l = QLabel(text, parent)
        l.setWordWrap(True)
        l.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return l

    def _rows(self, form, parent, rows):
        for key, val in rows:
            if val:
                form.addRow(key + ":", self._sel(str(val), parent))


# ---------------------------------------------------------------- application chooser
class AppChooser(QDialog):
    def __init__(self, apps, theme, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Choose an application"))
        self.setMinimumSize(440, 480)
        self.apps = apps
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        self.filter = QLineEdit(self)
        self.filter.setPlaceholderText(_("Filter applications"))
        self.filter.textChanged.connect(self._refilter)
        lay.addWidget(self.filter)
        self.list = QListWidget(self)
        self.list.setIconSize(QSize(28, 28))
        self.list.setStyleSheet("QListWidget::item{padding:6px 8px;border-radius:6px;} "
                                "QListWidget::item:selected{background:%s;color:%s;}" %
                                ("rgba(%d,%d,%d,72)" % theme.accent.getRgb()[:3], theme.c["text"]))
        for i, (name, icon, _launch, _id) in enumerate(apps):
            it = QListWidgetItem(QIcon.fromTheme(icon) if icon else QIcon(), name)
            it.setData(Qt.UserRole, i)
            self.list.addItem(it)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        lay.addWidget(self.list, 1)
        self.always = QCheckBox(_("Always use this application"), self)
        lay.addWidget(self.always)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        bb.button(QDialogButtonBox.Ok).setText(_("Open"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _refilter(self, text):
        t = text.lower()
        for i in range(self.list.count()):
            self.list.item(i).setHidden(t not in self.list.item(i).text().lower())

    def chosen(self):
        it = self.list.currentItem()
        return self.apps[it.data(Qt.UserRole)] if it else None
