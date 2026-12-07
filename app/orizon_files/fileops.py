"""File operations in a worker thread: copy, move, trash, delete, restore, empty trash, compress, extract.

The GUI thread owns the dialogs; the worker asks it (conflict signal) and waits for the answer.
"""
import errno
import os
import shutil
import stat
import subprocess
import tarfile
import time
import zipfile

from PyQt5.QtCore import QMutex, QThread, QWaitCondition, pyqtSignal

from . import util
from .i18n import _

CHUNK = 1024 * 1024


class Cancelled(Exception):
    pass


def total_size(paths):
    total = 0
    for p in paths:
        try:
            if os.path.islink(p) or not os.path.isdir(p):
                total += os.lstat(p).st_size
            else:
                for root, dirs, files in os.walk(p):
                    for f in files:
                        try:
                            total += os.lstat(os.path.join(root, f)).st_size
                        except OSError:
                            pass
        except OSError:
            pass
    return total


def is_inside(path, folder):
    a, b = os.path.realpath(path), os.path.realpath(folder)
    return b == a or b.startswith(a + os.sep)


class OpWorker(QThread):
    progress = pyqtSignal(int, int, str)      # done bytes/items, total, current name
    conflict = pyqtSignal(str, str, bool)     # src, dst, is_dir
    finishedOps = pyqtSignal(list, list)      # result paths, errors

    TITLES = {"copy": "Copying", "move": "Moving", "trash": "Moving to Trash", "delete": "Deleting",
              "restore": "Restoring", "empty": "Emptying Trash", "compress": "Compressing", "extract": "Extracting"}

    def __init__(self, kind, sources, target=None, extra=None, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.sources = [os.path.abspath(s) if kind != "restore" else s for s in sources]
        self.target = target
        self.extra = extra                       # archive format / output name
        self.cancelled = False
        self.results = []
        self.pairs = []                          # (source, final destination) of every copied / moved item (for Undo)
        self.replaced = False                    # something was overwritten: this operation cannot be undone
        self.errors = []
        self._done = 0
        self._total = 1
        self._t0 = time.time()
        self._mutex = QMutex()
        self._cond = QWaitCondition()
        self._answer = None
        self._sticky = None                      # "replace" / "skip" / "keep" applied to all

    # ---- called from the GUI thread
    def cancel(self):
        self.cancelled = True
        self.resolve("cancel", False)

    def resolve(self, choice, apply_all):
        self._mutex.lock()
        self._answer = choice
        if apply_all and choice in ("replace", "skip", "keep"):
            self._sticky = choice
        self._cond.wakeAll()
        self._mutex.unlock()

    # ---- worker side
    def _ask(self, src, dst, is_dir):
        ans = self._ask_user(src, dst, is_dir)
        if ans == "replace":
            self.replaced = True
        return ans

    def _ask_user(self, src, dst, is_dir):
        if self._sticky:
            return self._sticky
        self._mutex.lock()
        self._answer = None
        self._mutex.unlock()
        self.conflict.emit(src, dst, is_dir)
        self._mutex.lock()
        while self._answer is None and not self.cancelled:
            self._cond.wait(self._mutex, 200)
        ans = self._answer or "cancel"
        self._mutex.unlock()
        return ans

    def _tick(self, n, name):
        self._done += n
        if self.cancelled:
            raise Cancelled()
        self.progress.emit(self._done, self._total, name)

    def run(self):
        try:
            getattr(self, "_run_" + self.kind)()
        except Cancelled:
            pass
        except Exception as e:                      # never let the thread die silently
            self.errors.append(str(e))
        self.finishedOps.emit(self.results, self.errors)

    # ---- copy / move
    def _run_copy(self):
        self._transfer(move=False)

    def _run_move(self):
        self._transfer(move=True)

    def _transfer(self, move):
        self._total = max(1, total_size(self.sources)) if not move else max(1, len(self.sources) * 1024)
        dst_dir = self.target
        for src in self.sources:
            if self.cancelled:
                break
            name = os.path.basename(src.rstrip("/"))
            dst = os.path.join(dst_dir, name)
            try:
                if not os.path.lexists(src):
                    raise OSError(_("“{path}” does not exist.").format(path=src))
                if os.path.isdir(src) and not os.path.islink(src) and is_inside(src, dst_dir):
                    raise OSError("%s: %s" % (name, "cannot copy a folder into itself"))
                same_dir = os.path.dirname(src) == os.path.normpath(dst_dir)
                if same_dir and move:
                    self.results.append(src)
                    continue
                if same_dir and not move:
                    dst = util.unique_path(os.path.join(dst_dir, _copy_name(name)))
                final = self._move_one(src, dst) if move else self._copy_one(src, dst)
                if final:
                    self.pairs.append((src, final))
                    self.results.append(final)
            except Cancelled:
                raise
            except Exception as e:
                self.errors.append("%s: %s" % (name, e))

    def _move_one(self, src, dst):
        self._tick(0, os.path.basename(src))
        if os.path.lexists(dst):
            is_dir = os.path.isdir(dst) and not os.path.islink(dst)
            ans = self._ask(src, dst, is_dir)
            if ans == "cancel":
                raise Cancelled()
            if ans == "skip":
                return None
            if ans == "keep":
                dst = util.unique_path(dst)
            elif is_dir and os.path.isdir(src):
                self._copy_one(src, dst)
                self._remove(src)
                self._tick(1024, "")
                return dst
            else:
                self._remove(dst)
        try:
            os.rename(src, dst)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            dst = self._copy_one(src, dst) or dst
            self._remove(src)
        self._tick(1024, os.path.basename(src))
        return dst

    def _copy_one(self, src, dst):
        """Copy one item; returns where it ended up (None when the user skipped it)."""
        name = os.path.basename(src)
        if os.path.islink(src):
            if os.path.lexists(dst):
                dst = self._conflict_target(src, dst, False)
                if dst is None:
                    return None
                self._remove(dst)
            os.symlink(os.readlink(src), dst)
            return dst
        if os.path.isdir(src):
            if os.path.lexists(dst) and not os.path.isdir(dst):
                dst = self._conflict_target(src, dst, True)
                if dst is None:
                    return None
            elif os.path.isdir(dst):
                ans = self._ask(src, dst, True)
                if ans == "cancel":
                    raise Cancelled()
                if ans == "skip":
                    return None
                if ans == "keep":
                    dst = util.unique_path(dst)
            os.makedirs(dst, exist_ok=True)
            for e in sorted(os.scandir(src), key=lambda x: x.name):
                try:
                    self._copy_one(e.path, os.path.join(dst, e.name))
                except Cancelled:
                    raise
                except Exception as ex:
                    self.errors.append("%s: %s" % (e.name, ex))
            try:
                shutil.copystat(src, dst, follow_symlinks=False)
            except OSError:
                pass
            return dst
        if os.path.lexists(dst):
            dst = self._conflict_target(src, dst, False)
            if dst is None:
                return None
        self._copy_file(src, dst, name)
        return dst

    def _conflict_target(self, src, dst, is_dir):
        ans = self._ask(src, dst, is_dir)
        if ans == "cancel":
            raise Cancelled()
        if ans == "skip":
            return None
        if ans == "keep":
            return util.unique_path(dst)
        self.replaced = True
        if os.path.lexists(dst):
            self._remove(dst)
        return dst

    def _copy_file(self, src, dst, name):
        with open(src, "rb") as fi, open(dst, "wb") as fo:
            while True:
                buf = fi.read(CHUNK)
                if not buf:
                    break
                fo.write(buf)
                self._tick(len(buf), name)
        try:
            shutil.copystat(src, dst)
        except OSError:
            pass
        self._tick(0, name)

    @staticmethod
    def _remove(path):
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

    # ---- trash / delete / restore
    def _run_trash(self):
        self._total = max(1, len(self.sources))
        for src in self.sources:
            if self.cancelled:
                break
            err = util.trash_item(src)
            if err:
                self.errors.append("%s: %s" % (os.path.basename(src), err))
            else:
                self.results.append(src)
            self._tick(1, os.path.basename(src))

    def _run_delete(self):
        self._total = max(1, len(self.sources))
        for src in self.sources:
            if self.cancelled:
                break
            try:
                self._remove(src)
                if util.in_trash(src):
                    try:
                        os.remove(os.path.join(util.trash_info_dir(), os.path.basename(src) + ".trashinfo"))
                    except OSError:
                        pass
                self.results.append(src)
            except OSError as e:
                self.errors.append("%s: %s" % (os.path.basename(src), e.strerror or e))
            self._tick(1, os.path.basename(src))

    def _run_restore(self):
        self._total = max(1, len(self.sources))
        for name in self.sources:
            if self.cancelled:
                break
            dest, err = util.restore_item(name)
            if err:
                self.errors.append("%s: %s" % (name, err))
            else:
                self.results.append(dest)
            self._tick(1, name)

    def _run_empty(self):
        try:
            names = os.listdir(util.trash_files_dir())
        except OSError:
            names = []
        self._total = max(1, len(names))
        for n in names:
            if self.cancelled:
                break
            try:
                self._remove(os.path.join(util.trash_files_dir(), n))
                try:
                    os.remove(os.path.join(util.trash_info_dir(), n + ".trashinfo"))
                except OSError:
                    pass
            except OSError as e:
                self.errors.append("%s: %s" % (n, e.strerror or e))
            self._tick(1, n)
        try:                                       # leftovers of items whose payload is gone
            for n in os.listdir(util.trash_info_dir()):
                if not os.path.lexists(os.path.join(util.trash_files_dir(), n[:-10])):
                    os.remove(os.path.join(util.trash_info_dir(), n))
        except OSError:
            pass

    # ---- archives
    def _run_compress(self):
        fmt = self.extra or "zip"
        base = os.path.basename(self.sources[0].rstrip("/")) if len(self.sources) == 1 else "Archive"
        if len(self.sources) == 1:
            base = os.path.splitext(base)[0] if os.path.isfile(self.sources[0]) else base
        folder = os.path.dirname(self.sources[0])
        out = util.unique_path(os.path.join(folder, base + (".zip" if fmt == "zip" else ".tar.gz")))
        files = []
        for s in self.sources:
            parent = os.path.dirname(s)
            if os.path.isdir(s) and not os.path.islink(s):
                files.append((s, os.path.relpath(s, parent)))
                for root, dirs, fs in os.walk(s):
                    for d in dirs:
                        full = os.path.join(root, d)
                        files.append((full, os.path.relpath(full, parent)))
                    for f in fs:
                        full = os.path.join(root, f)
                        files.append((full, os.path.relpath(full, parent)))
            else:
                files.append((s, os.path.relpath(s, parent)))
        self._total = max(1, len(files))
        try:
            if fmt == "zip":
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                    for full, arc in files:
                        z.write(full, arc)
                        self._tick(1, os.path.basename(full))
            else:
                with tarfile.open(out, "w:gz") as t:
                    for full, arc in files:
                        t.add(full, arc, recursive=False)
                        self._tick(1, os.path.basename(full))
            self.results.append(out)
        except Cancelled:
            try:
                os.remove(out)
            except OSError:
                pass
            raise

    def _run_extract(self):
        for src in self.sources:
            if self.cancelled:
                break
            name = os.path.basename(src)
            dest = self.target
            if self.extra == "folder":
                stem = name
                for ext in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst", ".tgz", ".zip", ".tar", ".7z", ".rar"):
                    if stem.lower().endswith(ext):
                        stem = stem[: -len(ext)]
                        break
                dest = util.unique_path(os.path.join(self.target, stem))
            os.makedirs(dest, exist_ok=True)
            self._total = max(1, self._total)
            try:
                self._extract_one(src, dest)
                self.results.append(dest)
            except Cancelled:
                raise
            except Exception as e:
                self.errors.append("%s: %s" % (name, e))
            self._tick(1, name)

    def _extract_one(self, src, dest):
        low = src.lower()
        if low.endswith(".zip") and zipfile.is_zipfile(src):
            with zipfile.ZipFile(src) as z:
                members = z.infolist()
                self._total = max(self._total, len(members))
                root = os.path.realpath(dest)
                for m in members:
                    target = os.path.realpath(os.path.join(dest, m.filename))
                    if not (target == root or target.startswith(root + os.sep)):
                        continue                                   # zip-slip guard
                    z.extract(m, dest)
                    mode = (m.external_attr >> 16) & 0o7777
                    if mode and not m.is_dir():
                        try:
                            os.chmod(target, mode)
                        except OSError:
                            pass
                    self._tick(1, m.filename)
            return
        if tarfile.is_tarfile(src):
            with tarfile.open(src) as t:
                members = t.getmembers()
                self._total = max(self._total, len(members))
                root = os.path.realpath(dest)
                safe = []
                for m in members:
                    target = os.path.realpath(os.path.join(dest, m.name))
                    if target == root or target.startswith(root + os.sep):
                        safe.append(m)
                for m in safe:
                    t.extract(m, dest)
                    self._tick(1, m.name)
            return
        for exe, args in (("7z", ["x", "-y", "-o" + dest, src]), ("7za", ["x", "-y", "-o" + dest, src]),
                          ("bsdtar", ["-xf", src, "-C", dest]), ("unrar", ["x", "-y", src, dest + os.sep])):
            path = shutil.which(exe)
            if path:
                r = subprocess.run([path] + args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                if r.returncode == 0:
                    return
                raise OSError(r.stderr.decode("utf-8", "replace").strip()[-200:] or "extraction failed")
        raise OSError("no tool to open this archive (install p7zip-full)")


def _copy_name(name):
    """'a.txt' -> 'a - Copy.txt' (the localized word comes from the Russian/English table)."""
    from .i18n import LANG
    word = "копия" if LANG == "ru" else "copy"
    stem, ext = os.path.splitext(name)
    if name.endswith((".tar.gz", ".tar.xz", ".tar.bz2")):
        stem, ext = name.rsplit(".tar.", 1)[0], ".tar." + name.rsplit(".tar.", 1)[1]
    return "%s (%s)%s" % (stem, word, ext)
