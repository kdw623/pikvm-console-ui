"""Tests for kvmd-ui-themes over its unix socket (direct and fake-pstrun writers).

Run from anywhere: python3 tests/test_themes_service.py (Linux, Python 3; uses /tmp).
A fake kvmd answers the upload login check: the cookie auth_token=good is signed in.
"""
import http.client
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SVC = os.path.join(ROOT, "server", "kvmd-ui-themes.py")
THEMES = os.path.join(ROOT, "themes")
KVMD_SOCK = "/tmp/uit-fake-kvmd.sock"
fails = 0


# ----- Fake kvmd: GET /auth/check -> 200 only for the right cookie -----------
class _FakeKvmd(http.server.BaseHTTPRequestHandler):
    def address_string(self):
        return "x"

    def log_message(self, *_):
        pass

    def do_GET(self):
        ok = (self.path == "/auth/check" and "auth_token=good" in self.headers.get("Cookie", ""))
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", "0")
        self.end_headers()


def start_fake_kvmd():
    if os.path.exists(KVMD_SOCK):
        os.unlink(KVMD_SOCK)
    srv = socketserver.ThreadingUnixStreamServer(KVMD_SOCK, _FakeKvmd)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class UConn(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.upath = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.upath)


def req(sock, method, path, body=None, headers=None, raw=None, ctype=None):
    c = UConn(sock)
    h = dict(headers or {})
    if raw is not None:
        data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
    else:
        data = (json.dumps(body).encode() if body is not None else None)
    if data is not None:
        h.setdefault("Content-Type", ctype or "application/json")
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    out = r.read()
    try:
        j = json.loads(out)
    except Exception:
        j = out.decode(errors="replace")
    return r.status, j, dict(r.getheaders())


def check(name, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:400]}"))
    if not cond:
        fails += 1


def start(tmp, writer, extra=()):
    sock = f"{tmp}/svc.sock"
    if os.path.exists(sock):
        os.unlink(sock)
    p = subprocess.Popen([sys.executable, SVC, "--socket", sock, "--data-dir", f"{tmp}/data", "--writer", writer,
                          "--tmp-dir", tmp, "--flag-file", f"{tmp}/flag", "--kvmd-socket", KVMD_SOCK, *extra],
                         stderr=subprocess.PIPE, text=True)
    for _ in range(50):
        if os.path.exists(sock):
            break
        time.sleep(0.05)
    return p, sock


def read(*parts):
    with open(os.path.join(THEMES, *parts), encoding="utf-8") as fh:
        return fh.read()


LAYOUT = """/*
 * @name Test Layout
 * @author Tester
 * @version 1.0
 * @description For tests.
 * @type layout
 */
#panel { width: 300px; }
.tb-label { display: none; }
"""


def run_suite(tmp, writer, extra=()):
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(f"{tmp}/data/themes")
    p, s = start(tmp, writer, extra)
    G = {"X-UI-Themes": "1"}
    A = {"X-UI-Themes": "1", "Cookie": "auth_token=good"}
    CSS = "text/css"
    ember = read("colors", "ember.css")
    moss = read("colors", "moss.css")
    compact = read("layouts", "compact-layout.css")

    def up(text, headers=A, query="", ctype=CSS):
        return req(s, "POST", "/upload" + query, None, headers, raw=text, ctype=ctype)

    try:
        st, j, h = req(s, "GET", "/state")
        r = j["result"]
        check(f"[{writer}] empty state", st == 200 and r["themes"] == [] and r["layouts"] == [] and r["active"] == "blue"
              and r["active_layout"] == "standard" and r["writable"], j)
        check(f"[{writer}] no-store header", h.get("Cache-Control") == "no-store", h)
        check(f"[{writer}] socket mode 660", oct(os.stat(s).st_mode & 0o777) == "0o660", oct(os.stat(s).st_mode))

        # --- upload guard + login check
        st, j, _ = up(ember, headers={"Cookie": "auth_token=good"})
        check(f"[{writer}] upload without guard header -> 403", st == 403, (st, j))
        st, j, _ = up(ember, headers=G)
        check(f"[{writer}] upload not signed in -> 401", st == 401 and "Sign in" in j["result"]["error"], (st, j))
        st, j, _ = up(ember, headers={**G, "Cookie": "auth_token=bad"})
        check(f"[{writer}] upload with a bad cookie -> 401", st == 401, (st, j))

        # --- color themes (CSS)
        st, j, _ = up(ember)
        check(f"[{writer}] upload ember.css", st == 200 and j["result"]["saved"] == "ember" and j["result"]["kind"] == "colors", (st, j))
        st, j, _ = up(moss)
        names = [t["name"] for t in j["result"]["themes"]]
        moss_t = next((t for t in j["result"]["themes"] if t["id"] == "moss"), {})
        check(f"[{writer}] upload moss.css (base carbon), list sorted", st == 200 and names == ["Ember", "Moss"] and moss_t.get("base") == "carbon", (st, names))
        st, j, _ = up(ember)
        check(f"[{writer}] duplicate -> 409", st == 409 and "already exists" in j["result"]["error"], (st, j))
        st, j, _ = up(ember.replace("Warm charcoal", "Replaced"), query="?replace=1")
        desc = [t["description"] for t in j["result"]["themes"] if t["id"] == "ember"]
        check(f"[{writer}] replace=1 overwrites", st == 200 and desc and desc[0].startswith("Replaced"), (st, desc))
        legacy = {"format": "pikvm-console-ui-theme/1", "name": "Legacy", "base": "blue", "colors": {"accent": "#ff00ff"}}
        st, j, _ = up(json.dumps(legacy), ctype="application/json")
        check(f"[{writer}] legacy .json color theme still accepted", st == 200 and j["result"]["saved"] == "legacy", (st, j))

        hdr = "/*\n * @name Bad\n * @type colors\n */\n"
        bad_colors = [
            ("CSS injection via braces", hdr + ":root { --bg: red; } body { background: url(http://x/) } :root { --text: #fff; }", "single \":root { }\" block"),
            ("url() as a value", hdr + ":root { --bg: url(http://x/); }", "Not a valid color"),
            ("non-variable property", hdr + ":root { color: red; }", "Only color variables"),
            ("unknown variable", hdr + ":root { --background: #fff; }", "Unknown color names"),
            ("other selectors", hdr + "body { --bg: #000; }", "single \":root { }\" block"),
            ("no name", "/*\n * @type colors\n */\n:root { --bg: #000; }", "needs a name"),
            ("built-in name", "/*\n * @name Carbon\n */\n:root { --bg: #000; }", "built-in"),
            ("bad base", "/*\n * @name X\n * @base light\n */\n:root { --bg: #000; }", "must be one of"),
            ("bad type", "/*\n * @name X\n * @type sparkles\n */\n:root { --bg: #000; }", "@type"),
            ("unclosed comment", hdr + ":root { --bg: #000; } /* oops", "never closed"),
            ("empty colors", hdr + ":root { }", "at least one color"),
        ]
        for label, text, msg in bad_colors:
            st, j, _ = up(text)
            check(f"[{writer}] reject color theme: {label}", st == 400 and msg in j["result"]["error"], (st, j))
        ok_vals = "/*\n * @name Values\n */\n:root { --bg: #abc; --text: #aabbccdd; --accent: hsl(210 50% 40%); --accent-soft: hsla(210, 50%, 40%, .2); --surface: rgb(1 2 3 / 50%) }"
        st, j, _ = up(ok_vals)
        saved = next((t for t in j["result"]["themes"] if t["id"] == "values"), {}) if st == 200 else {}
        check(f"[{writer}] accept hex3/hex8/hsl/hsla/rgb-slash, default type colors", st == 200 and saved.get("colors", {}).get("surface") == "rgb(1 2 3 / 50%)", (st, j))

        # --- layout themes
        st, j, _ = up(LAYOUT)
        check(f"[{writer}] upload a layout theme", st == 200 and j["result"]["kind"] == "layout" and j["result"]["saved"] == "test-layout", (st, j))
        st, j, _ = up(compact)
        check(f"[{writer}] upload compact.css from the themes folder", st == 200 and j["result"]["saved"] == "compact", (st, j))
        big = LAYOUT.replace("Test Layout", "Big One") + "".join(f".x{i} {{ margin: {i}px; }}\n" for i in range(900))
        st, j, _ = up(big)
        check(f"[{writer}] layout over 4 KB ({len(big) // 1024} KB) accepted", st == 200, (st, j))
        lhdr = "/*\n * @name Evil\n * @type layout\n */\n"
        bad_layouts = [
            ("url()", lhdr + "body { background: url(https://evil.example/x.png); }", "url()"),
            ("URL() uppercase", lhdr + "body { background: URL(https://evil.example/x.png); }", "url()"),
            ("@import", lhdr + "@import 'https://evil.example/x.css';", "@import"),
            ("escape trick u\\72l(", lhdr + "body { background: u\\72l(https://evil.example/); }", "Backslashes"),
            ("image-set()", lhdr + "body { background: image-set('x.png' 1x); }", "image-set()"),
            ("src()", lhdr + "body { background: src('x'); }", "src()"),
            ("expression()", lhdr + "body { width: expression(alert(1)); }", "expression()"),
            ("< (style breakout)", lhdr + "body { color: red; } </style><script>alert(1)</script>", "\"<\""),
            ("unbalanced braces", lhdr + "body { color: red; ", "braces"),
            ("extra closing brace", lhdr + "body { color: red; } }", "braces"),
            ("unclosed comment", lhdr + "body { color: red; } /* oops", "never closed"),
            ("empty", lhdr + "  /* just a comment */ ", "no CSS"),
            ("built-in name", "/*\n * @name Standard\n * @type layout\n */\nbody { margin: 0; }", "built-in layout"),
        ]
        for label, text, msg in bad_layouts:
            st, j, _ = up(text)
            check(f"[{writer}] reject layout: {label}", st == 400 and msg in j["result"]["error"], (st, j))
        st, j, _ = up("x" * (65 * 1024))
        check(f"[{writer}] reject 65 KB body -> 413", st == 413, (st, j))
        st, j, _ = up("{}", ctype="text/html")
        check(f"[{writer}] reject wrong content type -> 415", st == 415, (st, j))

        # --- selection
        st, j, _ = req(s, "POST", "/select", {"id": "moss"}, G)
        check(f"[{writer}] select color theme moss", st == 200 and j["result"]["active"] == "moss", (st, j))
        st, j, _ = req(s, "POST", "/select-layout", {"id": "compact"}, G)
        check(f"[{writer}] select layout compact (state carries its CSS)", st == 200 and j["result"]["active_layout"] == "compact"
              and "@name Compact" in j["result"]["active_layout_css"], (st, j))
        st, j, _ = req(s, "GET", "/active")
        r = j["result"]
        check(f"[{writer}] /active returns colors + layout CSS", st == 200 and r["id"] == "moss" and r["theme"]["base"] == "carbon"
              and r["layout"]["id"] == "compact" and "#panel" not in "" and "@type layout" in r["layout"]["css"], (st, j))
        st, j, _ = req(s, "POST", "/select-layout", {"id": "nope"}, G)
        check(f"[{writer}] select unknown layout -> 404", st == 404, (st, j))
        st, j, _ = req(s, "POST", "/select", {"id": "carbon"}, G)
        check(f"[{writer}] select built-in color theme", st == 200 and j["result"]["active"] == "carbon", (st, j))
        st, j, _ = req(s, "GET", "/state")
        check(f"[{writer}] /state lists layouts without their CSS", all("css" not in l for l in j["result"]["layouts"]) and len(j["result"]["layouts"]) == 3, j)

        # --- downloads are CSS, and round-trip
        st, body, h = req(s, "GET", "/themes/ember")
        check(f"[{writer}] download color theme as .css", st == 200 and h.get("Content-Type", "").startswith("text/css")
              and ":root {" in body and "@base blue" in body and "ember.css" in h.get("Content-Disposition", ""), (st, h))
        st2, j2, _ = up(body.replace("@name Ember", "@name Ember Copy"))
        check(f"[{writer}] downloaded color theme uploads again", st2 == 200 and j2["result"]["saved"] == "ember-copy", (st2, j2))
        st, body, h = req(s, "GET", "/layouts/compact")
        check(f"[{writer}] download layout as .css", st == 200 and "@type layout" in body and "compact-layout.css" in h.get("Content-Disposition", ""), (st, h))
        st, j, _ = req(s, "GET", "/themes/..%2F..%2Fetc%2Fpasswd")
        check(f"[{writer}] path traversal -> 404", st == 404, (st, j))

        # --- delete
        st, j, _ = req(s, "DELETE", "/layouts/compact", None, G)
        check(f"[{writer}] delete active layout falls back to standard", st == 200 and j["result"]["active_layout"] == "standard"
              and "compact" not in [l["id"] for l in j["result"]["layouts"]], (st, j))
        req(s, "POST", "/select", {"id": "moss"}, G)
        st, j, _ = req(s, "DELETE", "/themes/moss", None, G)
        check(f"[{writer}] delete active color theme falls back to blue", st == 200 and j["result"]["active"] == "blue", (st, j))
        st, j, _ = req(s, "DELETE", "/themes/carbon", None, G)
        check(f"[{writer}] cannot delete built-in", st == 400, (st, j))
        st, j, _ = req(s, "DELETE", "/layouts/standard", None, G)
        check(f"[{writer}] cannot delete built-in layout", st == 400, (st, j))
        st, j, _ = req(s, "DELETE", "/themes/ember", None)
        check(f"[{writer}] delete without guard -> 403", st == 403, (st, j))

        with open(f"{tmp}/data/themes/broken.json", "w") as fh:
            fh.write("{oops")
        os.makedirs(f"{tmp}/data/layouts", exist_ok=True)
        with open(f"{tmp}/data/layouts/broken.css", "w") as fh:
            fh.write("/*\n * @name Broken\n * @type layout\n */\nbody { background: url(x) }")
        st, j, _ = req(s, "GET", "/state")
        check(f"[{writer}] broken files on disk are skipped", st == 200 and "broken" not in [t["id"] for t in j["result"]["themes"] + j["result"]["layouts"]], (st, j))

        # --- "Open this interface by default"
        flag = f"{tmp}/flag"
        st, j, _ = req(s, "GET", "/state")
        check(f"[{writer}] open_new_ui starts off, no flag", st == 200 and j["result"]["open_new_ui"] is False and not os.path.exists(flag), j)
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": True})
        check(f"[{writer}] settings without guard -> 403", st == 403, (st, j))
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": "yes"}, G)
        check(f"[{writer}] settings non-bool -> 400", st == 400, (st, j))
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": True}, G)
        check(f"[{writer}] turn on: state + flag file", st == 200 and j["result"]["open_new_ui"] is True and os.path.exists(flag)
              and oct(os.stat(flag).st_mode & 0o777) == "0o644", (st, j, os.path.exists(flag)))
        p.terminate()
        p.wait(5)
        os.unlink(flag)  # reboot wipes /run
        p, s = start(tmp, writer, extra)
        check(f"[{writer}] flag recreated on service start", os.path.exists(flag), os.listdir(tmp))
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": False}, G)
        check(f"[{writer}] turn off: flag removed", st == 200 and j["result"]["open_new_ui"] is False and not os.path.exists(flag), (st, j))
        # --- host OS setting, kept alongside "open by default"
        st, j, _ = req(s, "GET", "/state")
        check(f"[{writer}] host_os defaults to win", st == 200 and j["result"]["host_os"] == "win", j)
        st, j, _ = req(s, "POST", "/settings", {"host_os": "mac"}, G)
        check(f"[{writer}] set host_os mac", st == 200 and j["result"]["host_os"] == "mac" and j["result"]["open_new_ui"] is False, (st, j))
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": True}, G)
        check(f"[{writer}] open_new_ui on keeps host_os", st == 200 and j["result"]["host_os"] == "mac" and j["result"]["open_new_ui"] is True and os.path.exists(flag), (st, j))
        st, j, _ = req(s, "POST", "/settings", {"host_os": "linux"}, G)
        check(f"[{writer}] host_os change keeps open_new_ui and the flag", st == 200 and j["result"]["open_new_ui"] is True and os.path.exists(flag), (st, j))
        st, j, _ = req(s, "POST", "/settings", {"host_os": "amiga"}, G)
        check(f"[{writer}] bad host_os -> 400", st == 400 and "host_os" in j["result"]["error"], (st, j))
        st, j, _ = req(s, "POST", "/settings", {"theme": "x"}, G)
        check(f"[{writer}] unknown setting -> 400", st == 400, (st, j))
        st, j, _ = req(s, "POST", "/settings", {}, G)
        check(f"[{writer}] empty settings -> 400", st == 400, (st, j))
        req(s, "POST", "/settings", {"open_new_ui": False, "host_os": "win"}, G)

        # Macros
        key = {"event_type": "key", "event": {"key": "KeyA", "state": True}}
        wait = {"event_type": "delay", "event": {"millis": 1500}}

        def macro(name, events, headers=A, query=""):
            return req(s, "POST", "/macros/save" + query, {"name": name, "events": events}, headers)

        check(f"[{writer}] no macros at first", req(s, "GET", "/macros")[1]["result"]["macros"] == [])
        st, j, _ = macro("Log in", [key, wait])
        got = (j["result"].get("macros") or [{}])[0]
        check(f"[{writer}] macro saved", st == 200 and j["result"]["saved"] == "log-in" and (got["events"], got["millis"], got["power"]) == (2, 1500, False), (st, j))
        path = f"{tmp}/data/macros/log-in.json"
        check(f"[{writer}] macro file is private", os.stat(path).st_mode & 0o777 == 0o600, oct(os.stat(path).st_mode))
        check(f"[{writer}] macro comes back whole", req(s, "GET", "/macros/log-in")[1]["result"] == {"id": "log-in", "name": "Log in", "events": [key, wait]})
        check(f"[{writer}] saving needs a login", macro("X", [key], G)[0] == 401)
        check(f"[{writer}] saving needs the header", macro("X", [key], {"Cookie": "auth_token=good"})[0] == 403)
        check(f"[{writer}] same name -> 409", macro("log in", [key])[0] == 409)
        st, j, _ = macro("log in", [key], query="?replace=1")
        check(f"[{writer}] replaced, and the list notices", st == 200 and [(m["name"], m["events"]) for m in j["result"]["macros"]] == [("log in", 1)], (st, j))
        st, j, _ = macro("Einschalten ä", [{"event_type": "atx_button", "event": {"button": "power"}}])
        check(f"[{writer}] says when it uses the power buttons", st == 200 and j["result"]["macros"][0]["power"] is True, (st, j))
        ids = [macro(name, [key])[1]["result"].get("saved") for name in ("日本語", "русский")]
        check(f"[{writer}] names in other alphabets don't clash", None not in ids and len(set(ids)) == 2, ids)
        bad = [None, [], {}, "x", [1], [{"event_type": "eval", "event": {}}], [{"event_type": "key"}], [{"event_type": "delay", "event": {"millis": -1}}],
               [{"event_type": "delay", "event": {"millis": True}}], [{"event_type": "delay_random", "event": {"range": [1]}}]]
        check(f"[{writer}] bad recordings -> 400", [macro("bad", events)[0] for events in bad] == [400] * len(bad))
        check(f"[{writer}] no name, long name -> 400", macro("  ", [key])[0] == 400 and macro("x" * 41, [key])[0] == 400)
        big = [{"event_type": "mouse_move", "event": {"to": {"x": i, "y": -i}}} for i in range(20000)]
        check(f"[{writer}] a long recording fits", macro("big", big)[0] == 200 and len(req(s, "GET", "/macros/big")[1]["result"]["events"]) == 20000)
        st, j, _ = macro("huge", [key], {**A, "Content-Length": str(2 * 1024 * 1024 + 1)})
        check(f"[{writer}] too long -> 413", st == 413 and "2 MB" in j["result"]["error"], (st, j))
        check(f"[{writer}] no paths as ids", [req(s, m, "/macros/..%2Fsettings", None, A)[0] for m in ("GET", "DELETE")] == [404, 404] and os.path.exists(f"{tmp}/data/settings.json"))
        with open(f"{tmp}/data/macros/broken.json", "w") as fh:
            fh.write("{")
        check(f"[{writer}] a broken file is skipped", len(req(s, "GET", "/macros")[1]["result"]["macros"]) == 5)
        os.unlink(f"{tmp}/data/macros/broken.json")
        for item in req(s, "GET", "/macros")[1]["result"]["macros"]:
            st, j, _ = req(s, "DELETE", "/macros/" + item["id"], None, G)
        check(f"[{writer}] macros deleted", st == 200 and j["result"]["macros"] == [] and os.listdir(f"{tmp}/data/macros") == [], (st, j))
        check(f"[{writer}] deleting twice -> 404", req(s, "DELETE", "/macros/log-in", None, G)[0] == 404)

        leftovers = [f for f in os.listdir(tmp) if f.startswith(".ui-themes-")]
        check(f"[{writer}] no temp files left behind", not leftovers, leftovers)
    finally:
        p.terminate()
        p.wait(5)
    return p.stderr.read()


kvmd = start_fake_kvmd()
run_suite("/tmp/uit-direct", "direct")

# Fake kvmd-pstrun: records argv, requires "--", runs the command with KVMD_PST_DATA set.
fake = "/tmp/uit-fakepst"
os.makedirs(fake, exist_ok=True)
with open(f"{fake}/kvmd-pstrun", "w") as fh:
    fh.write('#!/bin/bash\necho "$@" >> /tmp/uit-pstrun.log\n[ "$1" = "--" ] || exit 9\nshift\nKVMD_PST_DATA=/tmp/uit-pst/data exec "$@"\n')
os.chmod(f"{fake}/kvmd-pstrun", 0o755)
if os.path.exists("/tmp/uit-pstrun.log"):
    os.unlink("/tmp/uit-pstrun.log")
run_suite("/tmp/uit-pst", "pstrun", ("--pstrun", f"{fake}/kvmd-pstrun"))
calls = open("/tmp/uit-pstrun.log").read().splitlines()
check("[pstrun] every write went through kvmd-pstrun --", calls and all(c.startswith("-- /usr/bin/") for c in calls), calls[:3])
print(f"pstrun calls: {len(calls)} (first: {calls[0] if calls else '-'})")

# Read-only fallback: storage folder missing
shutil.rmtree("/tmp/uit-ro", ignore_errors=True)
os.makedirs("/tmp/uit-ro")
p, s = start("/tmp/uit-ro", "pstrun", ("--pstrun", "/nonexistent/kvmd-pstrun"))
st, j, _ = req(s, "GET", "/state")
check("[readonly] state reports not writable", st == 200 and not j["result"]["writable"] and "missing" in j["result"]["reason"], j)
st, j, _ = req(s, "POST", "/select", {"id": "carbon"}, {"X-UI-Themes": "1"})
check("[readonly] writes refused with 503 + reason", st == 503 and "missing" in j["result"]["error"], (st, j))
st, j, _ = req(s, "POST", "/settings", {"open_new_ui": True}, {"X-UI-Themes": "1"})
check("[readonly] redirect setting refused with 503", st == 503 and not os.path.exists("/tmp/uit-ro/flag"), (st, j))
p.terminate()
p.wait(5)

# kvmd unreachable: uploads fail closed
kvmd.shutdown()
kvmd.server_close()
os.unlink(KVMD_SOCK)
shutil.rmtree("/tmp/uit-nokvmd", ignore_errors=True)
os.makedirs("/tmp/uit-nokvmd/data/themes")
p, s = start("/tmp/uit-nokvmd", "direct")
st, j, _ = req(s, "POST", "/upload", None, {"X-UI-Themes": "1", "Cookie": "auth_token=good"}, raw=read("colors", "ember.css"), ctype="text/css")
check("[no kvmd] upload refused (fails closed) with 503", st == 503 and "login" in j["result"]["error"], (st, j))
p.terminate()
p.wait(5)

print("\nALL PASS" if fails == 0 else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
