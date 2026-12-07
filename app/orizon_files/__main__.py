"""Entry point: python3 -m orizon_files [options] [folder ...]"""
import argparse
import os
import sys

from PyQt5.QtCore import Qt, QCoreApplication
from PyQt5.QtWidgets import QApplication


def _install_crash_handlers(util):
    """PyQt aborts the whole process when an exception escapes a slot. With a hook installed the error is logged to
    ~/.cache/orizon-files/crash.log and the app keeps running; native crashes leave a traceback there too."""
    def hook(exc_type, exc, tb):
        util.log_exception(exc_type, exc, tb)
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = hook
    try:
        import faulthandler
        os.makedirs(os.path.dirname(util.log_path()), exist_ok=True)
        global _FAULT_LOG
        _FAULT_LOG = open(util.log_path(), "a")
        faulthandler.enable(_FAULT_LOG)
    except Exception:
        pass


_FAULT_LOG = None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="orizon-files", description="Files — file manager for ORIZON")
    ap.add_argument("paths", nargs="*", help="folders to open (each in its own tab); trash:/// opens the Trash")
    ap.add_argument("--new-window", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--native-titlebar", action="store_true", help="use the window manager's title bar")
    ap.add_argument("--theme", choices=("auto", "light", "dark"), help="override the colour theme")
    ap.add_argument("--select", metavar="FILE", help="open the folder of FILE and select it")
    args, qt_args = ap.parse_known_args(argv if argv is not None else sys.argv[1:])

    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("orizon-files")
    app.setDesktopFileName("orizon-files")
    app.setApplicationDisplayName("Files")

    from . import branding, util
    from .theme import Theme, compositing_available
    from .window import MainWindow

    _install_crash_handlers(util)
    cfg = util.Config()
    if args.theme:
        cfg["theme"] = args.theme
    theme = Theme(cfg["theme"])
    if cfg["theme"] != "auto":
        app.setPalette(theme.palette())          # system-drawn parts (menus) follow a forced theme
    app.setStyleSheet(theme.qss())
    app.setWindowIcon(branding.app_icon(cfg))
    cfg["logo"] = "files"
    branding.install_user_icon(cfg)              # PNGs (16..256) + SVG in the user's icon theme: the task bar finds a sharp size

    csd = not (args.native_titlebar or cfg["native_titlebar"]) and compositing_available()
    win = MainWindow(cfg, theme, csd=csd)
    targets = [util.parse_location(p) for p in args.paths] or [util.start_location(cfg)]
    select = None
    if args.select:
        select = util.parse_location(args.select)
        targets = [os.path.dirname(select)]
    for i, t in enumerate(targets):
        if t != util.COMPUTER_URI and os.path.isfile(t):
            t = os.path.dirname(t)
        win.add_tab(t, select=(i == 0))
    if select:
        win.pane().select_paths([select])
    win.show()
    win.activateWindow()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
