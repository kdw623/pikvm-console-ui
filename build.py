#!/usr/bin/env python3
"""Build the PiKVM Console UI pages from templates + the stock kvm/index.html.

Usage: build.py <stock-web-root> <out-dir>
  stock-web-root: a copy of /usr/share/kvmd/web from the target kvmd version
"""
import hashlib
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text().strip()
# The ?v= on stylesheets and scripts: the version plus a fingerprint of their content, so browsers
# and CDNs fetch fresh copies after any change, even one shipped without a version bump.
_assets = hashlib.sha1()
for _f in sorted((ROOT / "share" / "ui").glob("*.*")):
    _assets.update(_f.name.encode() + b"\0" + _f.read_bytes())
ASSET_VERSION = VERSION + "-" + _assets.hexdigest()[:8]
STOCK = Path(sys.argv[1])
OUT = Path(sys.argv[2])

stock_html = (STOCK / "kvm/index.html").read_text()
stock = BeautifulSoup(stock_html, "html.parser")
icons = (ROOT / "src/icons.svg").read_text()

TERM_BAR = """
<div class="term-bar">
  <div class="title">{{ic terminal}}PiKVM terminal</div>
  <div class="tb-spacer"></div>
  <button class="ghost" id="ui-term-paste" title="Paste from your clipboard">{{ic clipboard}}Paste</button>
  <div class="zoom"><button class="ghost icon" id="ui-term-zoom-out" title="Smaller text">{{ic minus}}</button><span id="ui-term-zoom">100%</span><button class="ghost icon" id="ui-term-zoom-in" title="Larger text">{{ic plus}}</button></div>
  <div class="tb-sep"></div>
  <button class="ghost" id="ui-term-end" title="Close the shell and its session">{{ic x}}End session</button>
</div>"""
FS_EXIT = '<button class="fs-exit" id="ui-fs-exit">{{ic x sm}}Exit full screen</button>'

# A compact full keyboard for phones. Keys use kvmd's own data-keypad-code, so the
# stock Keypad code (press / hold / lock, Caps light) drives them like the originals.
# Top row: one fixed row of 9 keys plus a page key that flips between these pages.
# (Stock key handlers cancel touch scrolling, so a swipeable row is unusable on phones.)
PHONE_PAGES = [
    ("Esc", [("Escape", "Esc"), ("Tab", "Tab"), ("Backquote", "`"), ("Minus", "-"), ("Equal", "="),
             ("BracketLeft", "["), ("BracketRight", "]"), ("Backslash", "\\"), ("Quote", "'")]),
    ("Nav", [("Comma", ","), ("Period", "."), ("Slash", "/"), ("Insert", "Ins"), ("Delete", "Del"),
             ("Home", "Home"), ("End", "End"), ("PageUp", "PgUp"), ("PageDown", "PgDn")]),
    ("F1-9", [(f"F{i}", f"F{i}") for i in range(1, 10)]),
    ("F10+", [("F10", "F10"), ("F11", "F11"), ("F12", "F12"), ("PrintScreen", "PrtSc"), ("CapsLock", "Caps"),
              ("Pause", "Pause"), ("ScrollLock", "ScrLk"), ("ContextMenu", "Menu"), ("NumLock", "NumLk")]),
]
PHONE_ROWS = [
    ("", [(f"Digit{i}", str(i)) for i in [1, 2, 3, 4, 5, 6, 7, 8, 9, 0]]),
    ("", [(f"Key{c}", c) for c in "QWERTYUIOP"]),
    ("", [(f"Key{c}", c) for c in "ASDFGHJKL"] + [("Semicolon", ";")]),
    ("", [("ShiftLeft", "Shift", 1.5, True)] + [(f"Key{c}", c) for c in "ZXCVBNM"] + [("Backspace", "&#9003;", 1.5)]),
    ("", [("ControlLeft", "Ctrl", 1.25, True), ("MetaLeft", "Win", 1.1, True), ("AltLeft", "Alt", 1.1, True),
          ("Space", "", 2.4), ("ArrowLeft", "&larr;"), ("ArrowUp", "&uarr;"), ("ArrowDown", "&darr;"),
          ("ArrowRight", "&rarr;"), ("Enter", "&#8629;", 1.4)]),
]


def phone_key(key):
    code, label = key[0], key[1]
    grow = key[2] if len(key) > 2 else 1
    hold = key[3] if len(key) > 3 else False
    extra = " data-keypad-allow-autohold" if hold else ""
    cls = " mod" if hold else (" sm" if len(label) > 3 and not label.startswith("&") else "")
    lamp = ('<img class="inline-lamp-small hid-keyboard-caps-led led-gray" src="../../share/svg/led-square.svg">'
            if code == "CapsLock" else "")
    return f'<div class="key{cls}" data-keypad-code="{code}"{extra} style="flex-grow: {grow}"><div class="label">{lamp}{label}</div></div>'


def phone_keyboard():
    dots = "".join("<i></i>" for _ in PHONE_PAGES)
    pages = "".join(
        f'<div class="kp-page{" on" if i == 0 else ""}" data-name="{name}">{"".join(phone_key(k) for k in keys)}</div>'
        for i, (name, keys) in enumerate(PHONE_PAGES))
    top = (f'<div class="kp-row kp-top"><div class="kp-pg" id="ui-kp-pg" title="More keys">'
           f'<span class="kp-pg-name">{PHONE_PAGES[1][0]}</span><span class="kp-pg-dots">{dots}</span></div>{pages}</div>')
    rows = [top] + [f'<div class="kp-row {cls}">{"".join(phone_key(k) for k in keys)}</div>' for cls, keys in PHONE_ROWS]
    return ('<div class="keypad" id="keyboard-phone">' + "".join(rows)
            + '<div class="kp-hint">Blue key flips the top row. Hold Shift, Ctrl, Alt or Win to latch it.</div></div>')


def stock_el(el_id):
    el = stock.find(id=el_id)
    if el is None:
        sys.exit(f"stock element not found: {el_id}")
    html = str(el)
    html = html.replace('"../share/', '"../../share/')
    if el_id == "stream-window":
        html = html.replace('<div class="stream-box-offline" id="stream-box">', FS_EXIT + '<div class="stream-box-offline" id="stream-box">', 1)
    if el_id == "keyboard-window":
        idx = html.rfind("</div>")
        html = html[:idx] + phone_keyboard() + html[idx:]
    if el_id == "webterm-window":
        html = re.sub(r'(<div class="window-header">.*?</div>\s*</div>)', lambda m: m.group(1) + TERM_BAR, html, count=1, flags=re.S)
    return html


def ic(args):
    name, *cls = args
    return f'<svg class="ic {" ".join(cls)}"><use href="#i-{name}"/></svg>'.replace('ic "', 'ic"')


THEME_BOOT = ('<script>try { var c = JSON.parse(localStorage.getItem("ui.themeCache") || "null"), d = document.documentElement; '
              'd.dataset.theme = (c && c.base) || localStorage.getItem("ui.theme") || "blue"; d.dataset.hostOs = localStorage.getItem("ui.hostOs") || "win"; '
              'if (c && c.css) { d.dataset.customTheme = c.id; var s = document.createElement("style"); s.id = "ui-theme-custom"; '
              's.textContent = c.css; document.head.appendChild(s); } } catch (e) {}</script>')


# Last thing in <head>, after every stylesheet, so a layout theme wins ties with the UI's own CSS
LAYOUT_BOOT = ('<script>try { var l = JSON.parse(localStorage.getItem("ui.layoutCache") || "null"); '
               'if (l && l.css) { document.documentElement.dataset.layoutTheme = l.id; var t = document.createElement("style"); '
               't.id = "ui-theme-layout"; t.textContent = l.css; document.head.appendChild(t); } } catch (e) {}</script>')


def tg(args):
    el_id, *flags = args
    return f'<label class="tg"><input type="checkbox" id="{el_id}" {" ".join(flags)}><span></span></label>'


def expand(text):
    def sub(m):
        kind, *args = m.group(1).split()
        if kind == "v":
            return ASSET_VERSION
        if kind == "version":
            return VERSION
        if kind == "icons":
            return icons
        if kind == "themeboot":
            return THEME_BOOT
        if kind == "layoutboot":
            return LAYOUT_BOOT
        if kind == "ic":
            return ic(args)
        if kind == "tg":
            return tg(args)
        if kind == "stock":
            return expand(stock_el(args[0]))
        raise ValueError(kind)
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"\{\{([^{}]+)\}\}", sub, text)
    return text


def check_ids(html, required, name):
    soup = BeautifulSoup(html, "html.parser")
    seen = {}
    for el in soup.find_all(id=True):
        seen[el["id"]] = seen.get(el["id"], 0) + 1
    dups = sorted(k for k, v in seen.items() if v > 1)
    missing = sorted(i for i in required if i not in seen)
    print(f"{name}: {len(seen)} ids, {len(dups)} duplicates, {len(missing)} missing")
    for d in dups:
        print("  DUP", d)
    for m in missing:
        print("  MISSING", m)
    return not dups and not missing


# Static ids the stock JS looks up with $("...")
js_dir = STOCK / "share/js"
required = set()
for f in list((js_dir / "kvm").glob("*.js")) + [js_dir / "wm.js"]:
    for m in re.finditer(r'\$\("([A-Za-z0-9_-]+)"\)', f.read_text()):
        required.add(m.group(1))
# $$("x") are class lookups, not ids; drop names only used that way
for cls in ["window", "modal", "menu-button", "window-full-tab", "__gpio-led", "navbar",
            "__switch-edid-new-data-text", "__switch-edid-new-name-input", "__switch-port-dummy-switch",
            "__switch-port-edid-selector", "__switch-port-name-input"]:  # made on the fly by switch.js
    required.discard(cls)

ok = True
for page, out in [("console.html", "ui/kvm/index.html"), ("home.html", "ui/index.html"), ("login.html", "share/ui/login/index.html")]:
    src = ROOT / "src" / page
    if not src.exists():
        continue
    html = expand(src.read_text())
    dest = OUT / out
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html)
    if page == "console.html":
        ok &= check_ids(html, required, page)

sys.exit(0 if ok else 1)
