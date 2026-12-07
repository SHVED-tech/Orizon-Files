#!/usr/bin/env python3
"""Generates the vector icons shipped with Files: window controls, tab close, path separator, folder set.

Run:  python3 tools/make_icons.py   (writes into orizon-files/app/assets)
The caption glyphs are drawn on a 16 px grid with 1 px strokes on half-pixel centres, so they stay sharp at 100 %.
The '#e6edf3' stroke is the template colour: the app recolours it for the current theme.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "orizon-files", "app", "assets")
ICONS = os.path.join(ROOT, "icons")
FOLDERS = os.path.join(ROOT, "folders")
T = "#e6edf3"


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def glyph16(name, body, sw="1"):
    w(os.path.join(ICONS, name + ".svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="%s" '
      'stroke-width="%s" stroke-linecap="round" stroke-linejoin="round">%s</svg>\n' % (T, sw, body))


def window_glyphs():
    glyph16("cap-minimize", '<path d="M3 8.5h10"/>')
    glyph16("cap-maximize", '<rect x="3.5" y="3.5" width="9" height="9" rx="1.6"/>')
    glyph16("cap-restore", '<path d="M6.5 3.5h4.4a1.6 1.6 0 0 1 1.6 1.6v4.4"/><rect x="3.5" y="6.5" width="6" height="6" rx="1.4"/>')
    glyph16("cap-close", '<path d="M3.6 3.6l8.8 8.8M12.4 3.6l-8.8 8.8"/>', "1.15")
    glyph16("cap-fullscreen",
            '<path d="M3.5 6.2V4.6a1.1 1.1 0 0 1 1.1-1.1h1.6M9.8 3.5h1.6a1.1 1.1 0 0 1 1.1 1.1v1.6'
            'M12.5 9.8v1.6a1.1 1.1 0 0 1-1.1 1.1H9.8M6.2 12.5H4.6a1.1 1.1 0 0 1-1.1-1.1V9.8"/>')
    glyph16("cap-fullscreen-exit",
            '<path d="M6.2 3.5v1.6a1.1 1.1 0 0 1-1.1 1.1H3.5M12.5 6.2h-1.6a1.1 1.1 0 0 1-1.1-1.1V3.5'
            'M9.8 12.5v-1.6a1.1 1.1 0 0 1 1.1-1.1h1.6M3.5 9.8h1.6a1.1 1.1 0 0 1 1.1 1.1v1.6"/>')
    # tab close: 12 px glyph on a 12 grid, drawn a little heavier because it is small
    w(os.path.join(ICONS, "tab-close.svg"),
      '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="%s" '
      'stroke-width="1.3" stroke-linecap="round"><path d="M2.8 2.8l6.4 6.4M9.2 2.8l-6.4 6.4"/></svg>\n' % T)
    # path separator: a larger, firmer chevron
    glyph16("crumb-sep", '<path d="M5.8 3.2 10.6 8l-4.8 4.8"/>', "1.5")


# --------------------------------------------------------------------------- folders
BACK_TOP, BACK_BOT = "#2f7fd4", "#1d5fb0"
FRONT_TOP, FRONT_BOT = "#63b8ff", "#2e8bf0"

FOLDER_BASE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
    '<defs>'
    '<linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>'
    '<linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s"/><stop offset="1" stop-color="%s"/></linearGradient>'
    '<linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#dbe9f8"/></linearGradient>'
    '</defs>'
    # soft ground shadow
    '<ellipse cx="32" cy="57.4" rx="23" ry="2.6" fill="#000" opacity=".18"/>'
    # back panel with the tab
    '<path d="M6 13.5A5.5 5.5 0 0 1 11.5 8h12.2c1.5 0 2.9.6 3.9 1.6l2.3 2.3c.6.6 1.4.9 2.3.9h20.3A5.5 5.5 0 0 1 58 18.3V48a5.5 5.5 0 0 1-5.5 5.5h-41A5.5 5.5 0 0 1 6 48z" fill="url(#b)"/>'
    # a sheet of paper peeking out
    '<rect x="10.5" y="16.5" width="43" height="13" rx="2.4" fill="url(#s)" opacity=".95"/>'
    # front panel + a thin light edge on top
    '<path d="M4 27.5A5.5 5.5 0 0 1 9.5 22h45A5.5 5.5 0 0 1 60 27.5V49a5.5 5.5 0 0 1-5.5 5.5h-45A5.5 5.5 0 0 1 4 49z" fill="url(#f)"/>'
    '<path d="M9.5 22.5h45A5 5 0 0 1 59.4 26" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="1"/>'
    '%s</svg>\n'
) % (BACK_TOP, BACK_BOT, FRONT_TOP, FRONT_BOT, "%s")

# glyphs sit in the middle of the front panel (32, 38.5), about 20 px tall, white
G = 'fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"'
GLYPHS = {
    "folder": "",
    "folder-home": '<path %s d="M23.5 39.5 32 31.5l8.5 8M26 37.2v8h12v-8"/><path %s d="M30 45.2v-4.6h4v4.6"/>' % (G, G),
    "folder-desktop": '<rect %s x="22.5" y="31" width="19" height="12" rx="2"/><path %s d="M28.5 46.5h7M32 43.2v3.3"/>' % (G, G),
    "folder-documents": '<path %s d="M26.5 30.5h8l4 4v10.2a1.6 1.6 0 0 1-1.6 1.6H26.5a1.6 1.6 0 0 1-1.6-1.6V32.1a1.6 1.6 0 0 1 1.6-1.6z"/><path %s d="M34 30.8v4h4M28.5 40h7M28.5 43h5"/>' % (G, G),
    "folder-downloads": '<path %s d="M32 30.5v11M27.2 37.2 32 42l4.8-4.8M25 46.2h14"/>' % G,
    "folder-pictures": '<rect %s x="23" y="30.5" width="18" height="15" rx="2.4"/><circle cx="29" cy="35.6" r="1.7" fill="#fff"/><path %s d="M23.6 43.2l5.2-4.4 3.6 3 3.2-2.6 5.2 4.4"/>' % (G, G),
    "folder-music": '<path %s d="M29.5 43.6V32.2l9-2v11.2"/><circle cx="27" cy="43.9" r="2.7" fill="#fff"/><circle cx="36" cy="41.7" r="2.7" fill="#fff"/>' % G,
    "folder-videos": '<rect %s x="22.8" y="31" width="18.4" height="14" rx="2.6"/><path d="M30 35v6l5.2-3z" fill="#fff"/>' % G,
    "folder-public": '<circle cx="32" cy="34.6" r="3.6" fill="#fff"/><path d="M24.6 46.2a7.4 6.4 0 0 1 14.8 0z" fill="#fff"/>',
    "folder-templates": '<rect %s x="23" y="30.5" width="18" height="15" rx="2.4" stroke-dasharray="3.4 2.8"/><path %s d="M27.5 36.5h9M27.5 40.5h5.5"/>' % (G, G),
}


def folders():
    for name, g in GLYPHS.items():
        w(os.path.join(FOLDERS, name + ".svg"), FOLDER_BASE % g)


if __name__ == "__main__":
    window_glyphs()
    folders()
    print("icons written to", os.path.abspath(ROOT))
