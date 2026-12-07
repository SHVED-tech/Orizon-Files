<div align="center">

# Files


Files is part of the [ORIZON](https://github.com/freesof/orizon-os) desktop, but it runs on any Debian 12 system
(KDE Plasma, GNOME, Xfce…). It is written in Python 3 + PyQt5 — no compiling, nothing to build.

## Features

- **This PC** — drives as tiles with a usage bar (and the standard folders); reachable from Quick access. Settings → Main screen picks what new tabs and windows open: Home folder or This PC.
- **Tabs like in a browser** — drag to reorder, drag out of the window to open it in a new window, drop into another Files window; **split view** (Ctrl+\\ or the tab menu) shows two tabs side by side.
- **Quick access** can be reordered by dragging (or Move up / Move down in the context menu).
- **Windows 11 layout** — tabs in the title bar, breadcrumb address bar with drop-down sub-folders, command bar
  (New · Cut · Copy · Paste · Rename · Delete · Sort · View), details pane.
- **GNOME 44 shapes** — flat colours, rounded cards, sidebar with free-space bars for drives.
- **ORIZON look** — the outline icon set, colours and the context menu geometry (8 px radius, 6 px highlight pill,
  translucent background) come from [orizon-os](https://github.com/freesof/orizon-os). Folder and file icons come from
  the system icon theme (ePapirus on ORIZON). Light and dark theme follow the system.
- **Views** — icons in four sizes (Ctrl + wheel), list, details; image thumbnails.
- **Search** — live filter while typing, <kbd>Enter</kbd> runs a recursive search.
- **File operations** — copy / cut / paste (compatible with the Dolphin and Nautilus clipboard), drag and drop
  (<kbd>Shift</kbd> moves, <kbd>Ctrl</kbd> copies), conflict dialog, progress with cancel.
- **Trash** — freedesktop.org Trash: restore, delete permanently, empty.
- **Archives** — compress to ZIP / tar.gz, extract here / to folder (7z and rar if the tools are installed).
- **Context menu** — drawn by the system style, with the entries other programs add (KDE service menus), Open with…,
  open in new tab / window, pin / unpin, copy path, terminal here, properties (with permissions).
- **Quick access** — pin any folder (context menu, or drag it onto the sidebar); unpin the standard entries too;
  right-click the empty sidebar to restore the defaults.
- **Drives** — mount / eject removable media; *Properties* of a drive shows capacity, file system, UUID, mount options,
  model, serial number, interface, SSD/HDD and partition details.
- **Settings tab** — theme, thumbnails, hidden files, default view.
- **Trash URLs** — `trash:`, `trash:/`, `trash:///` work on the command line, in the address bar and as a link
  (`x-scheme-handler/trash`); a `.desktop` link to the Trash opens it inside the app.


## Install

Debian 12 (bookworm), as root or with `sudo`:

```bash
git clone https://github.com/freesof/orizon-files.git
cd orizon-files
sudo ./install.sh
```

| Option | Meaning |
|---|---|
| `--default` | make Files the default application for folders (the previous one is restored on uninstall) |
| `--no-deps` | do not run apt; the dependencies must already be installed |

Dependencies installed through apt: `python3-pyqt5`, `python3-pyqt5.qtsvg`, `qt5-image-formats-plugins`, `xdg-utils`,
`libglib2.0-bin`, `udisks2`, `p7zip-full`, and (optional) `python3-gi` for the *Open with* list.

Start it from the application menu (**Files**) or from a terminal:

```bash
orizon-files [folder …]        # each folder opens in its own tab
orizon-files trash:///         # open the Trash
orizon-files --select ~/a.txt  # open the folder and select the file
```

Other flags: `--theme dark|light`, `--native-titlebar`.

## Uninstall

```bash
sudo ./uninstall.sh            # remove the program, menu entry and icons
sudo ./uninstall.sh --purge    # ...and the user settings
```

The apt packages are left in place because other programs may use them.

## Keyboard shortcuts

| Keys | Action | Keys | Action |
|---|---|---|---|
| <kbd>Ctrl+T</kbd> / <kbd>Ctrl+W</kbd> | new / close tab | <kbd>F2</kbd> | rename |
| <kbd>Ctrl+N</kbd> | new window | <kbd>Del</kbd> / <kbd>Shift+Del</kbd> | to Trash / delete permanently |
| <kbd>Ctrl+L</kbd> | edit the path | <kbd>Ctrl+C</kbd> / <kbd>X</kbd> / <kbd>V</kbd> | copy / cut / paste |
| <kbd>Ctrl+F</kbd> | search | <kbd>Ctrl+Shift+N</kbd> | new folder |
| <kbd>Alt+←</kbd> <kbd>→</kbd> <kbd>↑</kbd> | back / forward / up | <kbd>Ctrl+H</kbd> | hidden files |
| <kbd>Ctrl+Z</kbd> | undo | <kbd>Ctrl+Y</kbd> / <kbd>Ctrl+Shift+Z</kbd> | redo |
| <kbd>Backspace</kbd> / <kbd>Alt+Home</kbd> | back / home folder | <kbd>Ctrl+Shift+C</kbd> | copy path |
| <kbd>Ctrl+I</kbd> | invert selection | <kbd>Ctrl+Shift+A</kbd> | select none |
| <kbd>Ctrl+0</kbd> | reset zoom | <kbd>F6</kbd> | edit the path |
| <kbd>Alt+1…9</kbd> | go to tab N | <kbd>Ctrl+PgUp</kbd> / <kbd>PgDn</kbd> | previous / next tab |
| <kbd>Ctrl+,</kbd> | settings | <kbd>Ctrl+Q</kbd> | quit |
| <kbd>Ctrl+\</kbd> | split view | | |
| <kbd>F5</kbd> | refresh | <kbd>Alt+Shift+P</kbd> | details pane |
| <kbd>Ctrl+1/2/3</kbd> | details / icons / list | <kbd>Alt+Enter</kbd> | properties |
| <kbd>Ctrl +</kbd> <kbd>Ctrl -</kbd> | icon size | <kbd>F12</kbd> | terminal here |

## Notes

- The window is drawn by the app (client-side title bar with a soft shadow). Without a compositor (for example in some
  virtual machines) it falls back to the system title bar automatically; `--native-titlebar` forces that.
- Settings live in `~/.config/orizon-files/config.json`. Errors are written to `~/.cache/orizon-files/crash.log`.
- A new tab opens the main screen chosen in Settings (the Home folder by default).
- Undo/redo (Ctrl+Z / Ctrl+Y) covers copy, move, move to Trash, restore, rename, new folder/file, compress and extract-to-folder. It cannot undo permanent deletion, emptying the Trash, or anything where you chose “Replace”.

## Project layout

```
install.sh / uninstall.sh      installer and uninstaller
app/orizon_files/              the program (theme, window, pane, widgets, file operations, dialogs)
app/assets/icons/              ORIZON outline icons (from orizon-os) + window-control, tab and breadcrumb glyphs
app/assets/folders/            folder icons (generic + Home, Desktop, Documents, Downloads, Pictures, Music, Videos…)
app/assets/appicon/            application icon (the default logo)
tools/make_icons.py            regenerates the glyphs and folder icons
docs/                          screenshots
```

## License

GPL-3.0-or-later
