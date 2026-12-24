#!/usr/bin/env python3
"""Screen tests: the built pages in a real browser (Chrome) against a fake PiKVM.

Usage: python3 tests/test_ui.py <kvmd-web-root> [--shots DIR] [--only TEXT]
  kvmd-web-root: a copy of /usr/share/kvmd/web, or web/ in a clone of github.com/pikvm/kvmd
  --shots DIR:   save a screenshot after every test
  --only TEXT:   run only the tests with TEXT in their name

Needs: pip install playwright beautifulsoup4, and Chrome (or: playwright install chromium).
The video, kvmd's API and its WebSocket are fake. kvmd's own JavaScript and the theme service are real.
"""
import argparse
import filecmp
import functools
import http.client
import http.server
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
VERSION = (REPO / "VERSION").read_text().strip()
DESK = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><rect width="1920" height="1080" fill="#27405e"/>
<rect y="1020" width="1920" height="60" fill="#15202e"/><text x="960" y="560" fill="#fff" font-size="90" text-anchor="middle" font-family="sans-serif">Test desktop</text></svg>"""

INFO = {"node": {"host": "pikvm"}, "meta": {"server": {"host": "pikvm"}},
        "extras": {"webterm": {"name": "Terminal", "enabled": True, "started": True, "path": "extras/webterm/ttyd", "place": 10}},
        "fan": {"monitored": False, "state": None},
        "system": {"platform": {"base": "Arch", "model": "v3", "video": "hdmi", "board": "rpi4", "serial": "000"},
                   "kvmd": {"version": "4.246"}, "streamer": {"app": "ustreamer", "version": "6.67", "features": {"H264": True}},
                   "kernel": {"system": "Linux", "release": "6.6", "version": "x", "machine": "aarch64"}}}

MOCK_WS = r"""
(() => {
  localStorage.setItem("stream.mode", "mjpeg");
  const RealWS = window.WebSocket;
  const EV = %EVENTS%;
  class FakeWS {
    constructor(url) {
      this.url = url; this.readyState = 0; this.binaryType = "blob";
      if (!url.includes("/api/ws")) { setTimeout(() => this.onerror && this.onerror(new Event("error")), 10); return; }
      setTimeout(() => {
        this.readyState = 1; this.onopen && this.onopen(new Event("open"));
        for (const [t, e] of EV) this._emit(t, e);
        this._timer = setInterval(() => this._stream(), 700);
      }, 120);
    }
    _emit(t, e) { this.onmessage && this.onmessage({data: JSON.stringify({event_type: t, event: e})}); }
    _stream() {
      const img = document.getElementById("stream-image");
      const m = img && img.src.match(/key=([^&]+)/);
      const key = m ? decodeURIComponent(m[1]) : "x";
      document.cookie = `stream_client=${key}/cid1; path=/`;
      const stat = {}; stat["cid1"] = {fps: 26, extra_headers: false, advance_headers: false, dual_final_frames: false, zero_data: false, key: key};
      this._emit("streamer", {streamer: {instance_id: "", encoder: {type: "CPU", quality: 80},
        source: {online: true, desired_fps: 50, captured_fps: 26, resolution: {width: 1920, height: 1080}},
        stream: {queued_fps: 26, clients: 1, clients_stat: stat}}});
    }
    send(d) { (window.__sent = window.__sent || []).push(typeof d === "string" ? d : Array.from(new Uint8Array(d.buffer || d)).join(",")); if (d instanceof Uint8Array && d[0] === 0) { setTimeout(() => this.onmessage && this.onmessage({data: new Uint8Array([255]).buffer}), 5); } }
    close() { clearInterval(this._timer); this.readyState = 3; }
  }
  window.WebSocket = function(url, p) { return url.includes("/api/ws") ? new FakeWS(url) : new RealWS(url, p); };
  window.WebSocket.OPEN = 1;
})();
"""

EVENTS = [
    ["info", INFO],
    ["hid_keymaps", {"keymaps": {"default": "en-us", "available": ["de", "en-us", "fr", "ru"]}}],
    ["hid", {"enabled": True, "online": True, "busy": False, "connected": None,
             "jiggler": {"enabled": True, "active": False, "interval": 60},
             "keyboard": {"online": True, "leds": {"caps": False, "scroll": False, "num": False}, "outputs": {"available": [], "active": ""}},
             "mouse": {"online": True, "absolute": True, "outputs": {"available": ["usb", "usb_rel"], "active": "usb"}}}],
    ["atx", {"enabled": True, "busy": False, "leds": {"power": True, "hdd": False}}],
    ["ocr", {"enabled": True, "langs": {"default": ["eng"], "available": ["eng", "deu"]}}],
    ["gpio", {"model": {"scheme": {"inputs": {}, "outputs": {"__v3_usb_breaker__": {"switch": True, "pulse": {"delay": 0, "min_delay": 0, "max_delay": 0}}}},
                        "view": {"header": {"title": "GPIO"}, "table": []}},
              "state": {"inputs": {}, "outputs": {"__v3_usb_breaker__": {"online": True, "state": True, "busy": False}}}}],
    ["msd", {"enabled": True, "online": True, "busy": False,
             "drive": {"image": {"name": "rescue.iso", "size": 16809984, "complete": True, "in_storage": True, "removable": True, "cdromable": True, "writable": False, "proto": "local", "url": None},
                       "connected": False, "cdrom": True, "rw": False},
             "storage": {"images": {"rescue.iso": {"size": 16809984, "complete": True, "removable": True, "mod_ts": 1700000000, "proto": "local"}},
                         "parts": {"": {"size": 54428000000, "free": 54411000000, "writable": True}},
                         "downloading": None, "uploading": None}}],
    ["streamer", {"features": {"quality": True, "resolution": False, "h264": True},
                  "limits": {"desired_fps": {"min": 0, "max": 70}, "h264_bitrate": {"min": 25, "max": 20000}, "h264_gop": {"min": 0, "max": 60}},
                  "params": {"quality": 80, "desired_fps": 50, "h264_bitrate": 15800, "h264_gop": 0},
                  "applied": {"quality": 80, "desired_fps": 50, "h264_bitrate": 15800, "h264_gop": 0}}],
]



# ---------------------------------------------------------------- Fake PiKVM

class UnixConn(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.upath = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.upath)


class QuietFiles(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class FakeKvmd(http.server.BaseHTTPRequestHandler):  # Accepts every login
    def address_string(self):
        return "unix"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


class UnixHTTP(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class Env:
    """Built pages, a web server, the real theme service and a browser."""

    def __init__(self, stock, shots):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-test-"))
        self.shots = shots
        out = self.tmp / "out"
        subprocess.run([sys.executable, str(REPO / "build.py"), str(stock), str(out)], check=True)
        self.stale = [str(f.relative_to(out)) for f in sorted(out.rglob("*.html"))
                      if not (REPO / "web" / f.relative_to(out)).exists()
                      or not filecmp.cmp(f, REPO / "web" / f.relative_to(out), shallow=False)]
        root = self.tmp / "root"
        shutil.copytree(stock, root)
        shutil.copytree(out, root, dirs_exist_ok=True)
        for f in (REPO / "share/ui").glob("*.*"):
            shutil.copy(f, root / "share/ui")

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietFiles, directory=str(root)))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.kvmd = UnixHTTP(str(self.tmp / "kvmd.sock"), FakeKvmd)
        threading.Thread(target=self.kvmd.serve_forever, daemon=True).start()
        self.sock = str(self.tmp / "themes.sock")
        for name in ("themes", "layouts"):  # install.sh makes these on a PiKVM
            (self.tmp / "data" / name).mkdir(parents=True)
        self.svc = subprocess.Popen([sys.executable, str(REPO / "server/kvmd-ui-themes.py"), "--socket", self.sock, "--data-dir", str(self.tmp / "data"),
                                     "--writer", "direct", "--flag-file", str(self.tmp / "flag"), "--kvmd-socket", str(self.tmp / "kvmd.sock")],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if os.path.exists(self.sock):
                break
            time.sleep(0.1)

        self.pw = sync_playwright().start()
        try:
            self.browser = self.pw.chromium.launch(channel="chrome")
        except Exception:  # No Chrome: Playwright's own Chromium
            self.browser = self.pw.chromium.launch()

    def reset(self):
        """Back to the default themes and settings"""
        for path, body in (("select", {"id": "blue"}), ("select-layout", {"id": "standard"}), ("settings", {"host_os": "win", "open_new_ui": False})):
            self.themes("POST", "/" + path, json.dumps(body).encode(), {"content-type": "application/json", "x-ui-themes": "1"})
        state = json.loads(self.themes("GET", "/state")[1])["result"]
        for path in [f"/themes/{t['id']}" for t in state["themes"]] + [f"/layouts/{t['id']}" for t in state["layouts"]]:
            self.themes("DELETE", path, headers={"x-ui-themes": "1"})
        for macro in json.loads(self.themes("GET", "/macros")[1])["result"]["macros"]:
            self.themes("DELETE", "/macros/" + macro["id"], headers={"x-ui-themes": "1"})

    def themes(self, method, path, body=None, headers=None):
        conn = UnixConn(self.sock)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read(), {k: v for k, v in resp.getheaders() if k.lower() in ("content-type", "content-disposition")}

    def close(self):
        self.browser.close()
        self.pw.stop()
        self.svc.terminate()
        self.svc.wait()
        self.httpd.shutdown()
        self.kvmd.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)


class Page:
    """One fresh browser on one page, plus what it asked the PiKVM for and any script errors"""

    def __init__(self, env, path="/ui/kvm/", size=(1400, 900), phone=False, latest=VERSION, storage=None, macros=True):
        self.env, self.posts, self.errors, self.github = env, [], [], 0
        self.community, self.newer = [], {}  # Asked from the repo's themes/ folder; {theme id: pretend version}; community = None: offline
        self.latest, self.macros = latest, macros
        if phone:
            self.ctx = env.browser.new_context(**env.pw.devices["iPhone 13"])
            # Real iPhones say "iPhone" here, which makes kvmd load x-mobile.css
            self.ctx.add_init_script("Object.defineProperty(Navigator.prototype, 'platform', {get: () => 'iPhone'})")
        else:
            self.ctx = env.browser.new_context(viewport={"width": size[0], "height": size[1]})
        self.ctx.route(lambda url: not url.startswith(env.base), self.outside)
        self.ctx.route("**/api/**", self.api)
        self.ctx.route("https://api.github.com/**", self.release)
        self.ctx.route("https://raw.githubusercontent.com/**", self.repo)
        self.ctx.route("**/ui-themes/**", self.themes)
        self.ctx.route("**/streamer/stream**", lambda r: r.fulfill(body=DESK, content_type="image/svg+xml"))
        self.ctx.route("**/extras/webterm/**", lambda r: r.fulfill(body="<body>[root@pikvm ~]#</body>", content_type="text/html"))
        self.ctx.add_init_script(MOCK_WS.replace("%EVENTS%", json.dumps(EVENTS)))
        for key, value in (storage or {}).items():
            self.ctx.add_init_script(f"localStorage.getItem({json.dumps(key)}) === null && localStorage.setItem({json.dumps(key)}, {json.dumps(value)})")
        self.pg = self.ctx.new_page()
        self.pg.on("pageerror", lambda ex: self.errors.append(str(ex)))
        self.pg.on("response", lambda r: self.errors.append(f"{r.status} {r.url}") if r.status == 404 and not re.search(r"favicon|janus\.js", r.url) and not ("/macros" in r.url and not self.macros) else None)
        self.pg.goto(env.base + path)
        self.pg.wait_for_timeout(1500)

    def outside(self, route):
        self.errors.append(f"unexpected request to {route.request.url}")
        route.abort()

    def api(self, route):
        req = route.request
        if req.url.startswith("https://api.github.com/"):
            return route.fallback()
        path = req.url.split("/api/", 1)[1]
        if req.method == "POST":
            self.posts.append(path)
        if path.startswith("streamer/snapshot"):
            return route.fulfill(body=DESK, content_type="image/svg+xml")
        result = ({**INFO, "auth": {"enabled": True}} if path.startswith("info") else {})
        return route.fulfill(json={"ok": True, "result": result})

    def release(self, route):
        self.github += 1
        if self.latest is None:
            return route.abort()
        return route.fulfill(json={"tag_name": "v" + self.latest}, headers={"Access-Control-Allow-Origin": "*"})

    def repo(self, route):
        path = route.request.url.split("/kdw623/pikvm-console-ui/main/themes/", 1)[1]
        if self.community is None:
            return route.abort()
        self.community.append(path)
        text = (REPO / "themes" / path).read_text(encoding="utf-8")
        for theme_id, version in self.newer.items():
            if path == "index.json":
                index = json.loads(text)
                for theme in index["colors"] + index["layouts"]:
                    theme["version"] = (version if theme["id"] == theme_id else theme["version"])
                text = json.dumps(index)
            elif re.fullmatch(rf"\w+/(.*-)?{theme_id}(-layout)?\.css", path):
                text = re.sub(r"@version .*", f"@version {version}", text, count=1)
        return route.fulfill(body=text, content_type="text/plain; charset=utf-8", headers={"Access-Control-Allow-Origin": "*"})

    def themes(self, route):
        req = route.request
        if "/macros" in req.url and not self.macros:  # A theme service from before 0.9
            return route.fulfill(status=404, json={"ok": False, "result": {"error": "Not found"}})
        headers = {k: v for k, v in req.headers.items() if k in ("content-type", "x-ui-themes")}
        status, body, resp = self.env.themes(req.method, "/" + req.url.split("/ui-themes/", 1)[1], req.post_data_buffer, headers)
        return route.fulfill(status=status, body=body, headers=resp)

    def js(self, code, *args):
        return self.pg.evaluate(code, *args)

    def click(self, selector, wait=250):
        self.pg.click(selector)
        self.pg.wait_for_timeout(wait)

    def tap(self, selector, wait=300):
        self.pg.tap(selector)
        self.pg.wait_for_timeout(wait)

    def visible(self, selector):
        return self.pg.locator(selector).first.is_visible()

    def text(self, selector):
        return self.pg.locator(selector).first.inner_text().strip()

    def sent(self, action, wait=1600):
        """Key events that reached the PiKVM while doing something, like ["KeyA+", "KeyA-"]"""
        self.js("window.__sent = []")
        action()
        self.pg.wait_for_timeout(wait)
        return self.js("window.__sent.filter(s => s !== '0' && s.startsWith('1,')).map(s => s.split(',')).map(b => "
                       "String.fromCharCode(...b.slice(2).map(Number)) + (b[1] === '1' ? '+' : '-'))")

    def settings(self, tab):
        self.click("#tb-settings")
        self.click(f".tab[data-tab={tab}]")

    def sideways(self):
        return self.js("document.documentElement.scrollWidth - window.innerWidth")

    def spill(self, box):
        """Visible controls that stick out of the right edge of a box's content area"""
        return self.js("""(sel) => { const out = []; for (const box of document.querySelectorAll(sel)) {
            const b = box.getBoundingClientRect(); if (!b.width) continue;
            const right = b.right - parseFloat(getComputedStyle(box).paddingRight) + 0.6;
            for (const el of box.querySelectorAll("button, select, input, textarea, label, .row")) { const r = el.getBoundingClientRect();
                if (r.width > 1 && r.height > 1 && r.right > right && getComputedStyle(el).position !== "absolute") out.push(el.id || el.textContent.trim().slice(0, 30)); } } return out; }""", box)


# ---------------------------------------------------------------- Tests

TESTS = []


def test(func):
    TESTS.append(func)
    return func


def eq(got, want, what=""):
    assert got == want, f"{what + ': ' if what else ''}got {got!r}, expected {want!r}"


@test
def built_pages_are_committed(env):
    eq(env.stale, [], "web/ is out of date, run build.py")


@test
def console_loads(env):
    p = Page(env)
    assert p.visible("#stream-image"), "no video"
    p.pg.wait_for_function("document.querySelector('.tb-stream').textContent.includes('1920')", timeout=5000)
    eq(p.sideways(), 0, "sideways scroll")
    return p


@test
def every_panel_fits(env):
    p = Page(env)
    bad = {}
    for tab in ("keys", "text", "macros", "drive"):
        p.click(f".tab[data-tab={tab}]")
        bad[tab] = p.spill(".pbody")
    p.click("#tb-settings")
    for tab in ("video", "input", "interface", "system"):
        p.click(f".tab[data-tab={tab}]")
        bad[tab] = p.spill(".pbody")
    eq({k: v for k, v in bad.items() if v}, {}, "sticking out of the panel")
    return p


@test
def drive_panel(env):
    p = Page(env)
    p.click(".tab[data-tab=drive]")
    assert p.visible("#msd-remote-select-button")
    return p


@test
def windows_shortcuts(env):
    p = Page(env)
    eq(p.sent(lambda: p.click(".cad.os-win")), ["ControlLeft+", "AltLeft+", "Delete+", "Delete-", "AltLeft-", "ControlLeft-"])
    eq(p.sent(lambda: p.click(".sc.os-win[data-keyboard-shortcut='MetaLeft KeyL']")), ["MetaLeft+", "KeyL+", "KeyL-", "MetaLeft-"])
    eq(p.sent(lambda: p.click(".sc.os-win[data-keyboard-shortcut='MetaLeft ShiftLeft KeyS']")),
       ["MetaLeft+", "ShiftLeft+", "KeyS+", "KeyS-", "ShiftLeft-", "MetaLeft-"])
    return p


@test
def mac_mode_is_shared(env):
    p = Page(env)
    p.click("label[for=ui-host-os-mac]", 500)
    eq(p.sent(lambda: p.click(".cad.os-mac")), ["MetaLeft+", "AltLeft+", "Escape+", "Escape-", "AltLeft-", "MetaLeft-"])
    eq(p.sent(lambda: p.click(".sc.os-mac[data-keyboard-shortcut='ControlLeft ShiftLeft MetaLeft Digit4']")),
       ["ControlLeft+", "ShiftLeft+", "MetaLeft+", "Digit4+", "Digit4-", "MetaLeft-", "ShiftLeft-", "ControlLeft-"])
    eq(p.spill(".pbody"), [], "sticking out of the panel")
    p.ctx.close()
    p = Page(env)  # Another browser
    eq(p.js("document.documentElement.dataset.hostOs"), "mac")
    return p


EXIT_BUTTON = """(() => { const el = document.querySelector("#ui-fs-exit"); const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(innerWidth / 2, 32);
    return {shown: r.width > 0 && getComputedStyle(el).opacity === "1", blocks: Boolean(hit && hit.closest("#ui-fs-exit"))}; })()"""


@test
def full_screen_is_clear(env):
    """With a mouse the browser has its own way out, so nothing may cover the remote screen"""
    p = Page(env)
    p.click("#tb-fullscreen", 600)
    assert p.js("Boolean(document.fullscreenElement)"), "not in full screen"
    eq(p.js(EXIT_BUTTON), {"shown": False, "blocks": False}, "at the start")
    for (x, y) in ((400, 400), (700, 32), (700, 1)):
        p.pg.mouse.move(x, y)
        p.pg.wait_for_timeout(400)
        eq(p.js(EXIT_BUTTON), {"shown": False, "blocks": False}, f"mouse at {x}, {y}")
    return p


@test
def full_screen_exit_by_touch(env):
    p = Page(env, phone=True)
    p.js("document.querySelector('#tb-fullscreen').click()")
    p.pg.wait_for_timeout(600)
    if not p.js("Boolean(document.fullscreenElement)"):  # Needs a real tap
        p.pg.evaluate("document.body.addEventListener('click', () => document.querySelector('#tb-fullscreen').click(), {once: true, capture: true})")
        p.pg.touchscreen.tap(195, 300)
        p.pg.wait_for_timeout(600)
    assert p.js("Boolean(document.fullscreenElement)"), "not in full screen"
    eq(p.js(EXIT_BUTTON), {"shown": True, "blocks": True}, "at the start")
    over = p.js("[[60, 28], [300, 296], [100, innerHeight - 20]].filter(([x, y]) => !document.elementFromPoint(x, y).closest('#stream-window')).length")
    eq(over, 0, "bars on top of the picture")
    p.pg.wait_for_timeout(3400)
    eq(p.js(EXIT_BUTTON), {"shown": False, "blocks": False}, "after a moment")
    p.pg.touchscreen.tap(60, 400)
    p.pg.wait_for_timeout(400)
    eq(p.js(EXIT_BUTTON), {"shown": False, "blocks": False}, "after a tap in the middle")
    p.pg.touchscreen.tap(60, 20)
    p.pg.wait_for_timeout(400)
    eq(p.js(EXIT_BUTTON), {"shown": True, "blocks": True}, "after a tap at the top")
    p.tap("#ui-fs-exit", 500)
    assert not p.js("Boolean(document.fullscreenElement)"), "still in full screen"
    return p


@test
def onscreen_keyboard_close_button(env):
    p = Page(env)
    p.click("button[data-wm-window-show=keyboard-window]", 500)
    cut = p.js("""(() => { const h = document.querySelector("#keyboard-window .window-header").getBoundingClientRect();
        return [...document.querySelectorAll("#keyboard-window .window-buttons button")].map(b => b.getBoundingClientRect())
            .filter(r => r.width && (r.top < h.top || r.bottom > h.bottom)).length; })()""")
    eq(cut, 0, "buttons cut off by the title bar")
    return p


@test
def power_asks_first(env):
    p = Page(env)
    p.click("#atx-dropdown")
    p.click("#atx-reset-button")
    assert p.visible("#ui-confirm-ok"), "no confirmation"
    eq([x for x in p.posts if x.startswith("atx")], [], "sent before confirming")
    p.click("#ui-confirm-ok", 400)
    eq([x for x in p.posts if x.startswith("atx")], ["atx/click?button=reset"])
    return p


def record(p, name=None):
    """Record Ctrl+Alt+Del, and save it if it gets a name"""
    p.click(".tab[data-tab=macros]")
    p.click("#hid-recorder-record")
    p.click(".tab[data-tab=keys]")
    p.click(".cad.os-win", 700)
    p.click(".tab[data-tab=macros]")
    p.click("#hid-recorder-stop")
    if name:
        p.pg.fill("#ui-macro-name", name)
        p.click("#ui-macro-save-button", 600)


CAD = ["ControlLeft+", "AltLeft+", "Delete+", "Delete-", "AltLeft-", "ControlLeft-"]


@test
def save_and_play_macro(env):
    p = Page(env)
    p.click(".tab[data-tab=macros]")
    assert not p.visible("#ui-macro-save") and not p.visible("#ui-macro-label"), "nothing recorded, but there's something to save"
    record(p, "<b>Log in</b> & lock")
    eq(p.js("[...document.querySelectorAll('.macro .tc-name')].map(e => e.textContent)"), ["<b>Log in</b> & lock"])
    assert not p.visible("#ui-macro-save"), "asks to save it again"
    p.ctx.close()
    p = Page(env)  # Another browser
    p.click(".tab[data-tab=macros]", 500)
    eq(p.sent(lambda: p.click(".macro-main"), 2500), CAD)
    assert not p.visible(".macro.playing"), "still playing"
    assert not p.visible("#ui-macro-save"), "asks to save one from the list"
    eq(p.sent(lambda: p.click("#hid-recorder-play"), 2500), CAD, "again from the recorder")
    return p


@test
def macro_stop_and_repeat(env):
    p = Page(env)
    record(p, "Again and again")
    p.js("document.getElementById('hid-recorder-loop-switch').click()")
    p.js("window.__sent = []")
    p.click(".macro-main", 3000)
    assert p.visible(".macro.playing"), "stopped by itself"
    p.click(".macro-main", 300)  # It's the stop button now
    assert not p.visible(".macro.playing"), "didn't stop"
    count = p.js("window.__sent.filter(s => s.startsWith('1,')).length")
    assert count > len(CAD), f"didn't repeat ({count} key events)"
    p.pg.wait_for_timeout(1500)
    eq(p.js("window.__sent.filter(s => s.startsWith('1,')).length"), count, "key events after Stop")
    return p


@test
def macro_replace_and_delete(env):
    p = Page(env)
    record(p, "Lock")
    record(p)
    p.click(".macro-main", 400)  # Would throw away what was just recorded
    assert p.visible("div.modal"), "replaced an unsaved recording without asking"
    p.pg.locator("div.modal button", has_text="Cancel").click()
    p.pg.wait_for_timeout(400)
    assert p.visible("#ui-macro-save"), "the unsaved recording is gone"
    p.pg.fill("#ui-macro-name", "Lock")
    p.click("#ui-macro-save-button", 500)
    p.pg.locator("div.modal button", has_text="OK").click()
    p.pg.wait_for_timeout(600)
    eq(p.pg.locator(".macro").count(), 1, "macros after replacing")
    p.click(".macro-del", 400)
    p.pg.locator("div.modal button", has_text="OK").click()
    p.pg.wait_for_timeout(600)
    eq(p.pg.locator(".macro").count(), 0, "macros after deleting")
    return p


@test
def macro_every_event_type(env):
    events = [["key", {"key": "KeyA", "state": True}], ["delay", {"millis": 10}], ["key", {"key": "KeyA", "state": False}],
              ["mouse_move", {"to": {"x": -5, "y": 5}}], ["mouse_button", {"button": "left", "state": True}], ["mouse_wheel", {"delta": {"x": 0, "y": 5}}],
              ["mouse_relative", {"delta": [{"x": 1, "y": 2}], "squash": True}], ["print", {"text": "hi", "keymap": "en-us", "delay": 0}],
              ["atx_button", {"button": "power"}], ["gpio_switch", {"channel": "relay", "state": True}], ["gpio_pulse", {"channel": "relay"}],
              ["delay_random", {"range": {"min": 1, "max": 5}}], ["mouse_move_random", {"range": {"min": 0, "max": 5}}]]
    body = {"name": "Everything", "events": [{"event_type": kind, "event": event} for kind, event in events]}
    eq(env.themes("POST", "/macros/save", json.dumps(body).encode(), {"content-type": "application/json", "x-ui-themes": "1"})[0], 200)
    p = Page(env)
    p.click(".tab[data-tab=macros]", 400)
    assert "power" in p.text(".macro .tc-meta"), "doesn't say it presses the power button"
    p.click(".macro-main", 1500)
    eq([x.split("&")[0] for x in p.posts if not x.startswith("streamer")], ["hid/print?limit=0", "atx/click?button=power", "gpio/switch?channel=relay", "gpio/pulse?channel=relay"])
    assert "state=true" in next(x for x in p.posts if x.startswith("gpio/switch")), p.posts
    return p


@test
def macros_without_the_service(env):
    p = Page(env, macros=False)
    record(p)
    assert not p.visible("#ui-macro-save"), "offers to save, but can't"
    assert "export" in p.text("#ui-macro-note")
    return p


@test
def phone_macros(env):
    p = Page(env, phone=True)
    p.tap(".tab[data-tab=macros]")
    p.tap("#hid-recorder-record")
    p.pg.wait_for_timeout(300)
    p.tap(".tab[data-tab=keys]")
    p.tap(".cad.os-win", 700)
    p.tap(".tab[data-tab=macros]")
    p.tap("#hid-recorder-stop")
    p.pg.fill("#ui-macro-name", "A fairly long name for a macro on here")
    p.tap("#ui-macro-save-button", 600)
    eq(p.sent(lambda: p.tap(".macro-main"), 2500), CAD)
    p.tap("#hid-recorder-record")
    p.tap("#hid-recorder-stop")
    eq((p.sideways(), p.spill(".pbody")), (0, []))
    return p


@test
def terminal_tab_keeps_session(env):
    p = Page(env)
    p.js("window.__loads = 0; document.getElementById('webterm-iframe').addEventListener('load', () => window.__loads++)")
    p.click("#system-tool-webterm", 600)
    p.click("#tb-tab-console")
    p.click("#system-tool-webterm", 600)
    eq(p.js("window.__loads"), 1, "terminal loads")
    return p


@test
def upload_and_use_themes(env):
    p = Page(env)
    p.settings("interface")
    p.pg.set_input_files("#ui-theme-upload", str(REPO / "themes/colors/ember.css"))
    p.pg.wait_for_timeout(700)
    eq(p.js("document.documentElement.dataset.customTheme"), "ember")
    p.pg.set_input_files("#ui-theme-upload", str(REPO / "themes/layouts/compact-layout.css"))
    p.pg.wait_for_timeout(700)
    eq(p.js("document.documentElement.dataset.layoutTheme"), "compact")
    eq(p.js("document.head.lastElementChild.id"), "ui-theme-layout", "last style")
    return p


@test
def community_themes_are_linked(env):
    """The lists come from themes/ in the repo, and picking one adds it"""
    p = Page(env)
    p.settings("interface")
    eq(p.community, [], "asked GitHub before a list was opened")
    index = json.loads((REPO / "themes/index.json").read_text(encoding="utf-8"))
    names = lambda box: p.js(f"[...document.querySelectorAll('#{box} .theme-card')].map(c => c.dataset.id)")
    p.click("#ui-theme-dd-btn", 700)
    eq(names("ui-theme-list"), ["blue", "carbon"] + [t["id"] for t in index["colors"]])
    p.click("#ui-theme-list .theme-card[data-id=win-95] .tc-main", 900)
    eq(p.js("document.documentElement.dataset.customTheme"), "win-95")
    p.click("#ui-layout-dd-btn", 700)
    eq(names("ui-layout-list"), ["standard"] + [t["id"] for t in index["layouts"]])
    p.click("#ui-layout-list .theme-card[data-id=win-95] .tc-main", 900)
    eq(p.js("document.documentElement.dataset.layoutTheme"), "win-95")
    eq(p.community, ["index.json", "colors/retro-win-95.css", "layouts/retro-win-95-layout.css"], "requests to GitHub")
    state = json.loads(env.themes("GET", "/state")[1])["result"]
    eq((state["active"], state["active_layout"]), ("win-95", "win-95"), "saved on the PiKVM")
    return p


@test
def community_theme_update(env):
    p = Page(env)
    p.settings("interface")
    p.pg.set_input_files("#ui-theme-upload", str(REPO / "themes/layouts/compact-layout.css"))
    p.pg.wait_for_timeout(700)
    p.newer = {"compact": "7.5"}
    p.click("#ui-layout-dd-btn", 700)
    eq(p.js("document.querySelectorAll('#ui-layout-list .tc-up').length"), 1, "update buttons")
    p.click("#ui-layout-list .theme-card[data-id=compact] .tc-up", 900)
    eq(p.js("document.querySelectorAll('#ui-layout-list .tc-up').length"), 0, "update buttons after updating")
    assert "v7.5" in p.text("#ui-layout-dd-meta"), "still the old version"
    eq(p.js("document.documentElement.dataset.layoutTheme"), "compact")
    return p


@test
def community_themes_offline(env):
    p = Page(env)
    p.community = None
    p.settings("interface")
    p.click("#ui-theme-dd-btn", 700)
    eq(p.text("#ui-theme-list .theme-dd-group"), "Couldn't get the community themes from GitHub.")
    p.click("#ui-theme-list .theme-card[data-id=carbon] .tc-main", 500)
    eq(p.js("document.documentElement.dataset.theme"), "carbon")


@test
def surprise_me(env):
    """The random theme: never the one that's on, all of them before any repeats, and pairs stay together"""
    index = json.loads((REPO / "themes/index.json").read_text(encoding="utf-8"))
    pairs = {t["id"]: t.get("pair") for t in index["colors"]}
    eq(pairs["hot-dog-stand"], "win-95", "Hot Dog Stand's layout")
    p = Page(env)
    p.settings("interface")
    # Notes every combination that gets on the screen, however short
    p.js("""(() => { const d = document.documentElement.dataset; window.looks = [];
        new MutationObserver(() => looks.push((d.customTheme || d.theme) + '/' + (d.layoutTheme || 'standard'))).observe(document.documentElement, {attributes: true}); })()""")
    look = lambda: p.js("(() => { const d = document.documentElement.dataset; return [d.customTheme || d.theme, d.layoutTheme || 'standard']; })()")
    seen = [tuple(look())]
    solo = [t["id"] for t in index["layouts"] if not t.get("pair")]
    count = sum(1 if pair else 1 + len(solo) for pair in [*pairs.values(), None, None])
    for _ in range(count - 1):
        p.click("#ui-theme-surprise", 100)
        p.pg.wait_for_selector("#ui-theme-surprise[aria-busy=false]")
        p.pg.wait_for_timeout(100)
        seen.append(tuple(look()))
        assert not p.visible("#ui-theme-error"), p.text("#ui-theme-error")
    eq(len(set(seen)), count, "different looks before the first repeat")
    for colors, layout in seen:
        assert layout == pairs[colors] if pairs.get(colors) else layout in ("standard", *solo), f"{colors} came with {layout}"
    eq(set(p.js("looks")) - {"/".join(look) for look in seen}, set(), "mismatched on the way from one to the next")
    state = json.loads(env.themes("GET", "/state")[1])["result"]
    eq((state["active"], state["active_layout"]), seen[-1], "saved on the PiKVM")
    p.click("#ui-theme-surprise", 1000)
    assert tuple(look()) != seen[-1], "the same one twice in a row"
    return p


@test
def surprise_me_offline(env):
    """Without GitHub it picks from what's here, and a layout whose colors aren't here never shows up"""
    for path in ("colors/moss.css", "colors/cyberpunk.css", "layouts/cyberpunk-layout.css", "layouts/retro-win-95-layout.css"):
        eq(env.themes("POST", "/upload", (REPO / "themes" / path).read_bytes(), {"content-type": "text/css", "x-ui-themes": "1"})[0], 200, path)
    p = Page(env)
    p.community = None
    p.settings("interface")
    seen = {"blue/standard"}
    for _ in range(3):
        p.click("#ui-theme-surprise", 600)
        seen.add(p.js("(() => { const d = document.documentElement.dataset; return (d.customTheme || d.theme) + '/' + (d.layoutTheme || 'standard'); })()"))
    eq(seen, {"blue/standard", "carbon/standard", "moss/standard", "cyberpunk/cyberpunk"})
    assert not p.visible("#ui-theme-error"), p.text("#ui-theme-error")


@test
def light_and_retro_themes(env):
    """Every community color + layout pair: nothing sticks out, on a computer and on a phone, and hover text stays readable"""
    problems = {}
    for path in sorted((REPO / "themes/layouts").glob("*.css")):
        env.reset()
        for css, select in ((REPO / "themes/colors" / path.name.replace("-layout.css", ".css"), "select"), (path, "select-layout")):
            if css.exists():
                (status, body) = env.themes("POST", "/upload", css.read_bytes(), {"content-type": "text/css", "x-ui-themes": "1"})[:2]
                eq(status, 200, path.stem)
                env.themes("POST", "/" + select, json.dumps({"id": json.loads(body)["result"]["saved"]}).encode(), {"content-type": "application/json", "x-ui-themes": "1"})
        for phone in (False, True):
            p = Page(env, phone=phone)
            go = (p.tap if phone else p.click)
            bad = []
            for tab in ("keys", "text", "macros", "drive"):
                go(f".tab[data-tab={tab}]")
                bad += [tab] * bool(p.sideways() or p.spill(".pbody"))
            go("#tb-settings")
            for tab in ("video", "input", "interface", "system"):
                go(f".tab[data-tab={tab}]")
                bad += [tab] * bool(p.sideways() or p.spill(".pbody"))
            go(".pmode[data-mode=settings] .pbody:not(.hidden) [data-close-mode]")
            if not phone:
                assert p.visible(".tab[data-tab=keys]"), f"{path.stem}: the close button doesn't work"
                p.click(".tab[data-tab=keys]")
                p.pg.hover("[data-wm-window-show=keyboard-window]")
                (text, back) = p.js("(() => { const cs = getComputedStyle(document.querySelector('[data-wm-window-show=keyboard-window]')); return [cs.color, cs.backgroundColor]; })()")
                bad += ["hover text"] * (text == back)
            (light, white_logo) = p.js("""(() => { const g = document.createElement('canvas').getContext('2d'); // Turns any kind of color into red, green and blue
                g.fillStyle = getComputedStyle(document.getElementById('topbar')).backgroundColor; g.fillRect(0, 0, 1, 1); const c = g.getImageData(0, 0, 1, 1).data;
                return [(c[0] + c[1] + c[2]) / 3 > 127, getComputedStyle(document.querySelector('.tb-logo img')).filter.includes('invert')]; })()""")
            bad += ["the logo disappears"] * (light == white_logo)
            bad += p.errors
            if bad:
                problems[path.stem + (" on a phone" if phone else "")] = bad
            p.ctx.close()
    eq(problems, {})


CONTRAST = """(() => { const cs = getComputedStyle(document.documentElement);
    const lum = (name) => { const h = cs.getPropertyValue("--" + name).trim().slice(1);
        const v = [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(x => x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
    const out = {}; for (const [f, b] of [["text", "panel"], ["text-dim", "surface-2"], ["text-faint", "panel"], ["text-faint", "surface-2"], ["label", "panel"], ["accent-fg", "accent"]]) {
        const [a, c] = [lum(f), lum(b)].sort((x, y) => y - x); const r = (a + .05) / (c + .05); if (!(r >= 4.5)) out[f + " on " + b] = +r.toFixed(2); } return out; })()"""


@test
def text_is_readable(env):
    bad = {}
    p = Page(env)
    for theme in ("blue", "carbon"):
        p.js(f"document.documentElement.dataset.theme = '{theme}'")
        bad[theme] = p.js(CONTRAST)
    for path in sorted((REPO / "themes/colors").glob("*.css")):
        css = path.read_text(encoding="utf-8")
        base = re.search(r"@base (\w+)", css)
        p.js(f"(() => {{ document.documentElement.dataset.theme = {json.dumps(base[1] if base else 'blue')}; document.getElementById('t-css')?.remove(); const s = document.createElement('style'); s.id = 't-css'; "
             f"s.textContent = {json.dumps(css.replace(':root', ':root:root:root'))}; document.head.append(s); }})()")
        bad[path.stem] = p.js(CONTRAST)
    eq({k: v for k, v in bad.items() if v}, {}, "contrast under 4.5")
    return p


@test
def update_notice(env):
    p = Page(env, latest="99.1.0")
    eq(p.github, 1, "requests to GitHub")
    assert p.js("document.documentElement.classList.contains('has-update')"), "no dot on the gear"
    p.settings("system")
    eq(p.text("#ui-version"), VERSION)
    assert p.visible("#ui-update-box"), "no notice"
    eq(p.text("#ui-update-latest"), "99.1.0")
    p.pg.locator("#ui-update-auto-row").scroll_into_view_if_needed()
    p.js("window.onbeforeunload = null")
    p.pg.reload()
    p.pg.wait_for_timeout(1500)
    eq(p.github, 1, "requests to GitHub after a reload the same day")
    assert p.js("document.documentElement.classList.contains('has-update')"), "notice forgotten after a reload"
    p.settings("system")
    p.pg.locator("#ui-update-auto-row").scroll_into_view_if_needed()
    return p


@test
def up_to_date_and_offline(env):
    p = Page(env)
    p.settings("system")
    assert not p.visible("#ui-update-box"), "notice while up to date"
    eq(p.text("#ui-update-status"), "You're up to date.")
    p.latest = None
    p.click("#ui-update-check", 400)
    eq(p.text("#ui-update-status"), "Couldn't reach GitHub.")
    return p


@test
def update_check_can_be_off(env):
    p = Page(env, latest="99.1.0", storage={"ui.update.auto": "0"})
    eq(p.github, 0, "requests to GitHub")
    p.settings("system")
    p.click("#ui-update-check", 400)
    assert p.visible("#ui-update-box"), "Check now found nothing"
    return p


@test
def phone_keyboard(env):
    p = Page(env, phone=True)
    eq(p.sideways(), 0, "sideways scroll")
    p.tap("#ui-mb-kbd")
    p.tap("#ui-kbd-full", 600)
    eq(p.sideways(), 0, "sideways scroll with the keyboard open")
    eq(p.sent(lambda: p.tap("#keyboard-phone .key[data-keypad-code=KeyH]"), 400), ["KeyH+", "KeyH-"])
    out = p.js("[...document.querySelectorAll('#keyboard-phone .key')].map(k => k.getBoundingClientRect()).filter(r => r.width && r.right > innerWidth).length")
    eq(out, 0, "keys off screen")
    p.tap("#ui-kp-pg")
    assert p.visible("#keyboard-phone .key[data-keypad-code=Delete]"), "the blue key didn't flip the top row"
    return p


@test
def phone_settings_fit(env):
    p = Page(env, phone=True, latest="99.1.0")
    p.tap("#tb-settings")
    for tab in ("video", "input", "interface", "system"):
        p.tap(f".tab[data-tab={tab}]")
        eq((p.sideways(), p.spill(".pbody")), (0, []), tab)
    p.pg.locator("#ui-update-auto-row").scroll_into_view_if_needed()
    return p


@test
def small_laptop(env):
    p = Page(env, size=(1280, 620))
    squashed = {}
    for tab in ("keys", "text", "macros", "drive"):
        p.click(f".tab[data-tab={tab}]")
        squashed[tab] = p.js("""[...document.querySelectorAll(".pmode button")].filter(b => b.offsetWidth && !b.closest(".img-actions, .drive-status"))
            .filter(b => b.scrollHeight > b.clientHeight + 1 || b.offsetHeight < 24).map(b => b.id || b.textContent.trim().slice(0, 30) + " " + b.offsetHeight)""")
    p.click(".tab[data-tab=keys]")
    eq({k: v for k, v in squashed.items() if v}, {}, "squashed buttons")
    p.ctx.close()
    p = Page(env, size=(1000, 700))
    eq(p.sideways(), 0, "sideways scroll")
    return p


@test
def home_and_sign_in(env):
    for path in ("/ui/", "/share/ui/login/"):
        p = Page(env, path=path)
        eq(p.sideways(), 0, path)
        eq(p.errors, [], path)
        p.ctx.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stock", type=Path)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    env = Env(args.stock.resolve(), args.shots)
    failed = 0
    try:
        for func in TESTS:
            if args.only not in func.__name__:
                continue
            page = None
            try:
                env.reset()
                page = func(env)
                if page:
                    eq(page.errors, [], "errors on the page")
                print(f"PASS  {func.__name__}", flush=True)
            except Exception as ex:  # pylint: disable=broad-except
                failed += 1
                print(f"FAIL  {func.__name__}: {str(ex)[:600]}", flush=True)
            if page:
                if args.shots:
                    page.pg.screenshot(path=str(args.shots / f"{func.__name__}.png"))
                page.ctx.close()
    finally:
        env.close()
    print("ALL PASS" if not failed else f"{failed} FAILED")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
