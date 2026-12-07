"""Helpers that do not need Qt widgets: config, XDG folders, the freedesktop Trash, launching, drives."""
import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse

from PyQt5.QtCore import QMimeDatabase, QStandardPaths, QStorageInfo, QUrl

from .i18n import _

APP_ID = "orizon-files"
TRASH_URI = "trash:///"
COMPUTER_URI = "computer:///"          # the "This PC" page


# ---------------------------------------------------------------- config
def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_ID, "config.json")


DEFAULTS = {
    "theme": "auto",            # auto | light | dark
    "native_titlebar": False,
    "view": "icons",            # icons | details | list
    "icon_size": 64,
    "show_hidden": False,
    "thumbnails": True,
    "details_pane": False,
    "confirm_delete": True,
    "sort_column": 0,
    "sort_desc": False,
    "pinned": [],               # folders pinned to Quick access by the user
    "start": "home",            # the main screen: home | computer
    "order": [],                # Quick access entries in the user's order (paths, TRASH_URI)
    "hidden_places": [],        # standard Quick access entries the user unpinned (paths, or TRASH_URI)
    "logo": "files",            # legacy key: the logo is fixed now
    "width": 1180,
    "height": 740,
}


class Config(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(DEFAULTS))
        try:
            with open(config_path(), encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.update({k: v for k, v in data.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            os.makedirs(os.path.dirname(config_path()), exist_ok=True)
            tmp = config_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(self), f, indent=1, ensure_ascii=False)
            os.replace(tmp, config_path())
        except OSError:
            pass


# ---------------------------------------------------------------- places
def xdg_user_dirs():
    """~/.config/user-dirs.dirs as {'desktop': path, 'templates': path, 'publicshare': path, ...}."""
    out = {}
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        with open(os.path.join(base, "user-dirs.dirs"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line.startswith("XDG_") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip().strip('"').replace("$HOME", os.path.expanduser("~"))
                out[k[4:].rsplit("_DIR", 1)[0].lower()] = v
    except OSError:
        pass
    return out


def user_dir(kind):
    """Existing standard folder of the user (desktop, documents, downloads, pictures, music, videos, public, templates)."""
    loc = {
        "desktop": QStandardPaths.DesktopLocation, "documents": QStandardPaths.DocumentsLocation,
        "downloads": QStandardPaths.DownloadLocation, "pictures": QStandardPaths.PicturesLocation,
        "music": QStandardPaths.MusicLocation, "videos": QStandardPaths.MoviesLocation,
    }
    p = ""
    if kind in loc:
        p = QStandardPaths.writableLocation(loc[kind])
    else:                                    # public / templates: read from user-dirs.dirs (older Qt has no enum for them)
        p = xdg_user_dirs().get({"public": "publicshare"}.get(kind, kind), "")
    return p if p and os.path.isdir(p) else None


FOLDER_KINDS = (("desktop", "folder-desktop"), ("documents", "folder-documents"), ("downloads", "folder-downloads"),
                ("pictures", "folder-pictures"), ("music", "folder-music"), ("videos", "folder-videos"),
                ("public", "folder-public"), ("templates", "folder-templates"))


def special_folder_icons():
    """normalised path -> bundled folder icon kind (see theme.folder_icon) for the user's standard folders."""
    home = os.path.expanduser("~")
    out = {}
    for kind, icon in FOLDER_KINDS:
        p = user_dir(kind)
        if p and os.path.normpath(p) != os.path.normpath(home):
            out[os.path.normpath(p)] = icon
    out[os.path.normpath(home)] = "folder-home"
    return out


def standard_places():
    """The default Quick access folders: [(key, label, path, icon kind)]."""
    home = os.path.expanduser("~")
    out = [("home", _("Home"), os.path.normpath(home), "folder-home")]
    for key, label, icon in (("desktop", _("Desktop"), "folder-desktop"), ("documents", _("Documents"), "folder-documents"),
                             ("downloads", _("Downloads"), "folder-downloads"), ("pictures", _("Pictures"), "folder-pictures"),
                             ("music", _("Music"), "folder-music"), ("videos", _("Videos"), "folder-videos")):
        p = user_dir(key)
        if p and os.path.normpath(p) != os.path.normpath(home):
            out.append((key, label, os.path.normpath(p), icon))
    return out


def start_location(cfg):
    """Where new tabs and windows begin: the Home folder or This PC (Settings -> Main screen)."""
    return COMPUTER_URI if cfg["start"] == "computer" else os.path.expanduser("~")


def place_key(path):
    """Key under which a location is stored in the config (normalised path, or TRASH_URI)."""
    return path if path in (TRASH_URI, COMPUTER_URI) else os.path.normpath(path)


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)).replace(".0 ", " ")
        n /= 1024.0


# ---------------------------------------------------------------- Trash (freedesktop.org Trash spec, home trash)
def trash_root():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "Trash")


def trash_files_dir():
    return os.path.join(trash_root(), "files")


def trash_info_dir():
    return os.path.join(trash_root(), "info")


def ensure_trash():
    os.makedirs(trash_files_dir(), exist_ok=True)
    os.makedirs(trash_info_dir(), exist_ok=True)


def is_trash_path(path):
    p = os.path.normpath(path)
    return p == os.path.normpath(trash_files_dir())


def in_trash(path):
    p = os.path.normpath(path)
    t = os.path.normpath(trash_files_dir())
    return p == t or p.startswith(t + os.sep)


def trash_count():
    try:
        return len(os.listdir(trash_files_dir()))
    except OSError:
        return 0


def read_trashinfo(name):
    """(original absolute path, deletion date string) for an item in Trash/files, or (None, None)."""
    try:
        with open(os.path.join(trash_info_dir(), name + ".trashinfo"), encoding="utf-8", errors="replace") as f:
            orig = date = None
            for line in f:
                if line.startswith("Path="):
                    orig = urllib.parse.unquote(line[5:].strip())
                elif line.startswith("DeletionDate="):
                    date = line[13:].strip()
            return orig, date
    except OSError:
        return None, None


def unique_path(path):
    """path, or 'name (2).ext' style variant that does not exist yet."""
    if not os.path.lexists(path):
        return path
    d, n = os.path.split(path)
    stem, ext = os.path.splitext(n)
    if n.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")):
        stem, ext = n.rsplit(".tar.", 1)[0], ".tar." + n.rsplit(".tar.", 1)[1]
    i = 2
    while True:
        cand = os.path.join(d, "%s (%d)%s" % (stem, i, ext))
        if not os.path.lexists(cand):
            return cand
        i += 1


def trash_item(path):
    """Move one item to the home Trash. Returns None on success or an error string."""
    path = os.path.abspath(path)
    gio = shutil.which("gio")
    if gio:
        r = subprocess.run([gio, "trash", "--", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode == 0:
            return None
    try:
        ensure_trash()
        name = os.path.basename(path.rstrip("/")) or "item"
        dest = unique_path(os.path.join(trash_files_dir(), name))
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        info = os.path.join(trash_info_dir(), os.path.basename(dest) + ".trashinfo")
        with open(info, "w", encoding="utf-8") as f:
            f.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (urllib.parse.quote(path), stamp))
        try:
            os.rename(path, dest)
        except OSError:
            os.remove(info)
            return _("Could not move to Trash from this location")
        return None
    except OSError as e:
        return str(e)


def find_trashed(path):
    """Name inside Trash/files of the most recently trashed item that came from `path`, or None."""
    want = os.path.abspath(path)
    best, best_date = None, ""
    try:
        names = os.listdir(trash_info_dir())
    except OSError:
        return None
    for n in names:
        if not n.endswith(".trashinfo"):
            continue
        name = n[:-10]
        orig, date = read_trashinfo(name)
        if orig and os.path.normpath(orig) == want and os.path.lexists(os.path.join(trash_files_dir(), name)):
            if best is None or (date or "") >= best_date:
                best, best_date = name, date or ""
    return best


def restore_item(name):
    """Restore Trash/files/<name> to where it came from. Returns (new path or None, error or None)."""
    src = os.path.join(trash_files_dir(), name)
    orig, _date = read_trashinfo(name)
    if not orig:
        orig = os.path.join(os.path.expanduser("~"), name)
    try:
        os.makedirs(os.path.dirname(orig), exist_ok=True)
        dest = unique_path(orig)
        shutil.move(src, dest)
        try:
            os.remove(os.path.join(trash_info_dir(), name + ".trashinfo"))
        except OSError:
            pass
        return dest, None
    except (OSError, shutil.Error) as e:
        return None, str(e)


# ---------------------------------------------------------------- launching
def _spawn(cmd, cwd=None):
    try:
        subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def open_with_default(path):
    """Open a file with the default application; the project's orizon-open (if present) and xdg-open do the work."""
    for tool in ("orizon-open", "xdg-open", "gio"):
        exe = shutil.which(tool)
        if exe:
            cmd = [exe, "open", path] if tool == "gio" else [exe, path]
            if _spawn(cmd):
                return True
    return False


def open_new_window(path=None):
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "orizon_files", "--new-window"]
    if path:
        cmd.append(path)
    try:
        subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def open_terminal(path):
    if not os.path.isdir(path):
        path = os.path.dirname(path)
    cands = [
        ("konsole", ["--workdir", path]),
        ("gnome-terminal", ["--working-directory=" + path]),
        ("xfce4-terminal", ["--working-directory=" + path]),
        ("kitty", ["--directory", path]),
        ("alacritty", ["--working-directory", path]),
        ("x-terminal-emulator", []),
        ("xterm", []),
    ]
    for exe, args in cands:
        p = shutil.which(exe)
        if p and _spawn([p] + args, cwd=path):
            return True
    return False


def mime_of(path):
    return QMimeDatabase().mimeTypeForFile(path)


def default_app_name(path):
    """Display name of the default application for a file (needs python3-gi), else ''."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
        ai = Gio.AppInfo.get_default_for_type(mime_of(path).name(), False)
        return ai.get_display_name() if ai else ""
    except Exception:
        return ""


def apps_for(path):
    """[(display name, icon name, launcher)] of installed applications that can open the file (needs python3-gi)."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except Exception:
        return []
    mt = mime_of(path).name()
    seen, out = set(), []
    for ai in Gio.AppInfo.get_all_for_type(mt):
        if ai.get_id() in seen or not ai.should_show():
            continue
        seen.add(ai.get_id())
        out.append(_app_entry(ai, Gio))
    return out


def all_apps():
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except Exception:
        return []
    out = []
    for ai in Gio.AppInfo.get_all():
        if ai.should_show():
            out.append(_app_entry(ai, Gio))
    out.sort(key=lambda e: e[0].lower())
    return out


def _app_entry(ai, Gio):
    icon = ai.get_icon()
    icon_name = ""
    if icon is not None:
        try:
            icon_name = icon.get_names()[0]
        except Exception:
            icon_name = icon.to_string() if hasattr(icon, "to_string") else ""

    def launch(paths, ai=ai, Gio=Gio):
        ai.launch([Gio.File.new_for_path(p) for p in paths], None)
    return (ai.get_display_name(), icon_name, launch, ai.get_id())


def set_default_app(path, app_id):
    mt = mime_of(path).name()
    if shutil.which("xdg-mime"):
        _spawn(["xdg-mime", "default", app_id, mt])


# ---------------------------------------------------------------- drives
def volumes():
    """Mounted user-visible volumes: [(name, path, device, total, free)]."""
    out = []
    for v in QStorageInfo.mountedVolumes():
        try:
            if not v.isValid() or not v.isReady():
                continue
            root = v.rootPath()
            fs = bytes(v.fileSystemType()).decode("utf-8", "ignore")
            if fs in ("tmpfs", "devtmpfs", "proc", "sysfs", "cgroup2", "overlay", "squashfs", "efivarfs", "ramfs",
                      "devpts", "securityfs", "debugfs", "tracefs", "fusectl", "configfs", "pstore", "bpf", "autofs",
                      "mqueue", "hugetlbfs", "binfmt_misc", "fuse.portal", "fuse.gvfsd-fuse", "nsfs", "rpc_pipefs"):
                continue
            if root.startswith(("/boot", "/snap", "/var/lib", "/run/snapd", "/sys", "/proc", "/dev", "/run/user")) and \
                    not root.startswith(("/run/media",)):
                continue
            if root == "/":
                name = _("File system")
            else:
                name = v.displayName() or os.path.basename(root) or root
            out.append((name, root, bytes(v.device()).decode("utf-8", "ignore"), v.bytesTotal(), v.bytesAvailable()))
        except Exception:
            continue
    return out


def unmounted_partitions():
    """Removable partitions that are not mounted yet: [(label, device)] via lsblk (best effort)."""
    exe = shutil.which("lsblk")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "-J", "-o", "PATH,FSTYPE,LABEL,SIZE,RM,HOTPLUG,MOUNTPOINT,TYPE"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3)
        data = json.loads(r.stdout.decode("utf-8", "ignore"))
    except Exception:
        return []
    out = []

    def walk(devs):
        for d in devs:
            if d.get("type") == "part" and d.get("fstype") and d.get("fstype") not in ("swap", "crypto_LUKS", "LVM2_member") \
                    and not d.get("mountpoint") and (str(d.get("rm")) in ("1", "True", "true") or
                                                     str(d.get("hotplug")) in ("1", "True", "true")):
                out.append((d.get("label") or d.get("size") or d["path"], d["path"]))
            walk(d.get("children") or [])
    walk(data.get("blockdevices") or [])
    return out


def mount_device(dev):
    exe = shutil.which("udisksctl")
    if not exe:
        return None
    r = subprocess.run([exe, "mount", "-b", dev], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if r.returncode != 0:
        return None
    txt = r.stdout.decode("utf-8", "ignore")
    if " at " in txt:
        return txt.split(" at ", 1)[1].strip().rstrip(".")
    return None


def unmount_path(path, device=""):
    exe = shutil.which("udisksctl")
    if exe and device:
        r = subprocess.run([exe, "unmount", "-b", device], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if r.returncode == 0:
            return True
    for cmd in (["gio", "mount", "-u", path], ["umount", path]):
        if shutil.which(cmd[0]):
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            if r.returncode == 0:
                return True
    return False


def parse_location(arg):
    """CLI/address-bar text -> local path or TRASH_URI. Accepts trash:, trash:/, trash:///, file:///path, ~/x, relative paths."""
    arg = (arg or "").strip()
    if not arg:
        return os.path.expanduser("~")
    low = arg.lower()
    if low.startswith("trash:"):
        return TRASH_URI
    if low.startswith(("computer:", "thispc:")):
        return COMPUTER_URI
    if low.startswith("file:"):
        return QUrl(arg).toLocalFile() or "/" + urllib.parse.unquote(arg.split(":", 1)[1].lstrip("/"))
    if arg == "~" or arg.startswith("~/"):
        arg = os.path.expanduser(arg)
    return os.path.abspath(arg)


# ---------------------------------------------------------------- .desktop files (links, launchers)
def read_desktop(path):
    """The [Desktop Entry] group of a .desktop file as a dict (untranslated keys only); {} when unreadable."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            inside = False
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    if inside:
                        break
                    inside = line == "[Desktop Entry]"
                    continue
                if inside and "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    if "[" not in k:
                        out[k.strip()] = v.strip()
    except OSError:
        return {}
    return out


def desktop_target(path):
    """What a .desktop file is: ('trash', TRASH_URI) | ('dir', path) | ('file', path) | ('url', url) | ('app', None) | (None, None)."""
    d = read_desktop(path)
    kind = d.get("Type", "")
    if kind == "Link":
        url = d.get("URL", "").strip()
        low = url.lower()
        if low.startswith("trash:"):
            return "trash", TRASH_URI
        local = ""
        if low.startswith("file:"):
            local = QUrl(url).toLocalFile()
        elif url.startswith("/"):
            local = url
        if local:
            return ("dir" if os.path.isdir(local) else "file"), local
        if "://" in url:
            return "url", url
    elif kind == "Application":
        return "app", None
    return None, None


def launch_desktop_app(path):
    """Run a .desktop launcher (the Gio way keeps %-codes, working directory and startup notification right)."""
    gio = shutil.which("gio")
    if gio:
        return _spawn([gio, "launch", path])
    return False


def is_trusted_launcher(path):
    """A .desktop file may be started by a double click when it is executable or lives in an applications folder."""
    if os.access(path, os.X_OK):
        return True
    p = os.path.realpath(path)
    for d in _data_dirs():
        if p.startswith(os.path.join(d, "applications") + os.sep):
            return True
    return False


# ---------------------------------------------------------------- system context-menu entries (KDE service menus)
def _data_dirs():
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    dirs = [home] + [d for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    seen, out = set(), []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


_SERVICE_CACHE = {"sig": None, "entries": []}
_SKIP_EXEC = ("ark",)            # archives are handled by the built-in Compress / Extract entries


def _service_menu_files():
    files = []
    for d in _data_dirs():
        for sub in ("kio/servicemenus", "kservices5/ServiceMenus", "kservices5/servicemenus"):
            base = os.path.join(d, sub)
            try:
                for n in sorted(os.listdir(base)):
                    if n.endswith(".desktop"):
                        files.append(os.path.join(base, n))
            except OSError:
                continue
    return files


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _parse_service_file(path):
    """[(entry dict)] for every action of one service-menu file."""
    groups, cur = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    cur = groups.setdefault(line[1:-1], {})
                    continue
                if cur is not None and "=" in line:
                    k, v = line.split("=", 1)
                    if "[" not in k:                       # skip translated keys: Name[ru]=...
                        cur[k.strip()] = v.strip()
    except OSError:
        return []
    main = groups.get("Desktop Entry", {})
    if main.get("Hidden", "").lower() == "true" or main.get("NoDisplay", "").lower() == "true":
        return []
    only = [x for x in main.get("OnlyShowIn", "").split(";") if x]
    if only and "KDE" not in only:
        return []
    if "KDE" in [x for x in main.get("NotShowIn", "").split(";") if x]:
        return []
    if main.get("X-KDE-Protocols") and "file" not in main.get("X-KDE-Protocols", "").split(","):
        return []
    if main.get("X-KDE-ShowIfRunning") or main.get("X-KDE-Require"):
        return []
    try_exec = main.get("TryExec")
    if try_exec and not shutil.which(try_exec):
        return []
    mimes = [m for m in main.get("MimeType", "").replace(",", ";").split(";") if m]
    if not mimes:
        return []
    out = []
    for a in [x for x in main.get("Actions", "").split(";") if x]:
        g = groups.get("Desktop Action " + a)
        if not g or not g.get("Exec") or not g.get("Name"):
            continue
        try:
            first = shlex.split(g["Exec"])[0]
        except (ValueError, IndexError):
            continue
        if os.path.basename(first) in _SKIP_EXEC:
            continue
        out.append({
            "name": g["Name"], "icon": g.get("Icon") or main.get("Icon", ""), "exec": g["Exec"], "mimes": mimes,
            "submenu": main.get("X-KDE-Submenu", ""), "top": main.get("X-KDE-Priority", "") == "TopLevel",
            "min": _int(main.get("X-KDE-MinNumberOfUrls")), "max": _int(main.get("X-KDE-MaxNumberOfUrls")),
            "exact": _int(main.get("X-KDE-RequiredNumberOfUrls")),
            "file": path,
        })
    return out


def _service_entries():
    files = _service_menu_files()
    try:
        sig = tuple((p, os.stat(p).st_mtime) for p in files)
    except OSError:
        sig = tuple(files)
    if _SERVICE_CACHE["sig"] != sig:
        entries = []
        for p in files:
            entries.extend(_parse_service_file(p))
        _SERVICE_CACHE["sig"], _SERVICE_CACHE["entries"] = sig, entries
    return _SERVICE_CACHE["entries"]


def _mime_info(path):
    """(is a directory, [mime type name + all its parents]) of one path."""
    mt = mime_of(path)
    return os.path.isdir(path), [mt.name()] + list(mt.allAncestors())


def _mime_matches(patterns, info):
    isdir, names = info
    for pat in patterns:
        if pat == "all/all":
            return True
        if pat == "all/allfiles" and not isdir:
            return True
        if pat.endswith("/*"):
            if any(n.startswith(pat[:-1]) for n in names):
                return True
        elif pat in names or (isdir and pat == "inode/directory"):
            return True
    return False


def expand_exec(template, paths, name="", icon="", desktop_file=""):
    """Argument list of an Exec= line with the freedesktop field codes (%f %F %u %U %d %D %n %N %c %i %k) filled in."""
    try:
        parts = shlex.split(template)
    except ValueError:
        return []
    urls = [urllib.parse.quote(p, safe="/") for p in paths]
    urls = ["file://" + u for u in urls]
    out = []
    for a in parts:
        if a == "%F":
            out.extend(paths)
        elif a == "%U":
            out.extend(urls)
        elif a == "%D":
            out.extend(os.path.dirname(p) for p in paths)
        elif a == "%N":
            out.extend(os.path.basename(p) for p in paths)
        else:
            a = (a.replace("%%", "\0").replace("%f", paths[0] if paths else "").replace("%u", urls[0] if urls else "")
                 .replace("%d", os.path.dirname(paths[0]) if paths else "").replace("%n", os.path.basename(paths[0]) if paths else "")
                 .replace("%c", name).replace("%i", ("--icon " + icon) if icon else "").replace("%k", desktop_file)
                 .replace("\0", "%"))
            if a:
                out.append(a)
    return out


def service_menu_actions(paths):
    """System context-menu entries (KDE service menus) for the selection: [{'name','icon','submenu','top','launch'}]."""
    paths = [p for p in paths if p]
    if not paths or any(in_trash(p) for p in paths):
        return []
    out = []
    n = len(paths)
    infos = [_mime_info(p) for p in paths]
    for e in _service_entries():
        if e["exact"] and n != e["exact"]:
            continue
        if e["min"] and n < e["min"]:
            continue
        if e["max"] and n > e["max"]:
            continue
        if not all(_mime_matches(e["mimes"], i) for i in infos):
            continue

        def launch(e=e, paths=list(paths)):
            args = expand_exec(e["exec"], paths, e["name"], e["icon"], e["file"])
            if args:
                _spawn(args, cwd=os.path.dirname(paths[0]) if os.path.isdir(os.path.dirname(paths[0])) else None)
        out.append({"name": e["name"], "icon": e["icon"], "submenu": e["submenu"], "top": e["top"], "launch": launch})
    return out


# ---------------------------------------------------------------- crash log
def log_path():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, APP_ID, "crash.log")


def log_exception(exc_type=None, exc=None, tb=None):
    """Append the current (or given) exception to ~/.cache/orizon-files/crash.log; returns the text."""
    if exc_type is None:
        exc_type, exc, tb = sys.exc_info()
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write("--- %s ---\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass
    return text


def restart_app(paths=()):
    """Start a fresh copy of the app and return (the caller then quits)."""
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "orizon_files", "--new-window"] + list(paths)
    try:
        subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- full information about a drive
def _truthy(v):
    return str(v).lower() in ("1", "true", "yes")


def _lsblk_chain(dev):
    """[record of the device, record of its parent, ...] from `lsblk -s` (a partition first, then the disk it is on)."""
    exe = shutil.which("lsblk")
    dev = (dev or "").split("[", 1)[0]
    if not exe or not dev.startswith("/"):
        return []
    cols = ["NAME", "PATH", "TYPE", "FSTYPE", "LABEL", "UUID", "SIZE", "MODEL", "VENDOR", "SERIAL", "RM", "HOTPLUG", "RO",
            "ROTA", "TRAN", "PTTYPE", "PARTLABEL", "PARTUUID", "PARTTYPENAME"]
    for cs in (cols, cols[:-1], cols[:12]):         # an old lsblk rejects unknown columns: retry with fewer
        try:
            r = subprocess.run([exe, "-J", "-b", "-s", "-o", ",".join(cs), dev], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return []
        if r.returncode != 0:
            continue
        try:
            data = json.loads(r.stdout.decode("utf-8", "ignore"))
        except ValueError:
            return []
        devs = data.get("blockdevices") or []
        chain, node = [], (devs[0] if devs else None)
        while node:
            chain.append(node)
            kids = node.get("children") or []
            node = kids[0] if kids else None
        return chain
    return []


def _mount_entry(mountpoint):
    """(mount options, source, super options) of a mount point from /proc/self/mountinfo (the last mount wins)."""
    best = ("", "", "")
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                p = line.split()
                if len(p) < 10 or "-" not in p:
                    continue
                mp = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), p[4])
                if mp == mountpoint:
                    i = p.index("-")
                    best = (p[5], p[i + 2] if len(p) > i + 2 else "", p[i + 3] if len(p) > i + 3 else "")
    except OSError:
        pass
    return best


def disk_info(path="", dev=""):
    """Everything known about a drive or partition as a flat dict (see keys below). `path` is its mount point
    (empty when it is not mounted), `dev` the block device."""
    info = {"path": path, "device": dev, "mounted": bool(path), "fs": "", "label": "", "uuid": "", "total": 0, "free": 0,
            "readonly": False, "block": 0, "mount_opts": "", "source": "", "dev_size": 0, "devtype": "", "model": "",
            "vendor": "", "serial": "", "transport": "", "rotational": None, "removable": False, "partlabel": "",
            "partuuid": "", "pttype": "", "parttype": "", "disk": ""}
    if path:
        try:
            si = QStorageInfo(path)
            info["fs"] = bytes(si.fileSystemType()).decode("utf-8", "ignore")
            info["label"] = si.name()
            info["total"], info["free"] = int(si.bytesTotal()), int(si.bytesFree())
            info["readonly"] = bool(si.isReadOnly())
            info["block"] = int(si.blockSize())
            if not dev:
                info["device"] = bytes(si.device()).decode("utf-8", "ignore")
        except Exception:
            pass
        info["mount_opts"], info["source"], _sup = _mount_entry(path)
    chain = _lsblk_chain(info["device"])
    if chain:
        part = chain[0]
        disk = next((c for c in chain if c.get("type") == "disk"), chain[-1])
        info["devtype"] = part.get("type") or ""
        info["dev_size"] = int(part.get("size") or 0)
        info["uuid"] = part.get("uuid") or ""
        info["fs"] = info["fs"] or part.get("fstype") or ""
        info["label"] = info["label"] or part.get("label") or ""
        info["partlabel"] = part.get("partlabel") or ""
        info["partuuid"] = part.get("partuuid") or ""
        info["parttype"] = part.get("parttypename") or ""
        info["pttype"] = part.get("pttype") or disk.get("pttype") or ""
        info["disk"] = disk.get("path") or ""
        for k, src in (("model", "model"), ("vendor", "vendor"), ("serial", "serial"), ("transport", "tran")):
            info[k] = (disk.get(src) or part.get(src) or "").strip()
        if disk.get("rota") is not None:
            info["rotational"] = _truthy(disk.get("rota"))
        info["removable"] = _truthy(disk.get("rm")) or _truthy(disk.get("hotplug")) or _truthy(part.get("hotplug"))
        info["readonly"] = info["readonly"] or _truthy(part.get("ro"))
    return info
