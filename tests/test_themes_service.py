"""Tests for kvmd-ui-themes over its unix socket (direct and fake-pstrun writers).

Run from anywhere: python3 tests/test_themes_service.py (Linux, Python 3; uses /tmp)."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SVC = os.path.join(ROOT, "server", "kvmd-ui-themes.py")
EX = os.path.join(ROOT, "themes")
fails = 0


class UConn(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.upath = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.upath)


def req(sock, method, path, body=None, headers=None, raw=None):
    c = UConn(sock)
    h = dict(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None:
        h.setdefault("Content-Type", "application/json")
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
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))
    if not cond:
        fails += 1


def start(tmp, writer, extra=()):
    sock = f"{tmp}/svc.sock"
    if os.path.exists(sock):
        os.unlink(sock)
    p = subprocess.Popen([sys.executable, SVC, "--socket", sock, "--data-dir", f"{tmp}/data", "--writer", writer,
                          "--tmp-dir", tmp, "--flag-file", f"{tmp}/flag", *extra], stderr=subprocess.PIPE, text=True)
    for _ in range(50):
        if os.path.exists(sock):
            break
        time.sleep(0.05)
    return p, sock


def run_suite(tmp, writer, extra=()):
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(f"{tmp}/data/themes")
    p, s = start(tmp, writer, extra)
    G = {"X-UI-Themes": "1"}
    ember = json.load(open(f"{EX}/ember.json"))
    moss = json.load(open(f"{EX}/moss.json"))
    try:
        st, j, h = req(s, "GET", "/state")
        check(f"[{writer}] empty state", st == 200 and j["result"]["themes"] == [] and j["result"]["active"] == "blue" and j["result"]["writable"], j)
        check(f"[{writer}] no-store header", h.get("Cache-Control") == "no-store", h)
        check(f"[{writer}] socket mode 660", oct(os.stat(s).st_mode & 0o777) == "0o660", oct(os.stat(s).st_mode))

        st, j, _ = req(s, "POST", "/themes", ember)
        check(f"[{writer}] upload without guard header -> 403", st == 403, (st, j))
        st, j, _ = req(s, "POST", "/themes", ember, G)
        check(f"[{writer}] upload ember", st == 200 and j["result"]["saved"] == "ember", (st, j))
        st, j, _ = req(s, "POST", "/themes", moss, G)
        names = [t["name"] for t in j["result"]["themes"]]
        check(f"[{writer}] upload moss, list sorted", st == 200 and names == ["Ember", "Moss"], (st, names))
        st, j, _ = req(s, "POST", "/themes", ember, G)
        check(f"[{writer}] duplicate -> 409", st == 409 and "already exists" in j["result"]["error"], (st, j))
        ember2 = dict(ember, description="Replaced")
        st, j, _ = req(s, "POST", "/themes?replace=1", ember2, G)
        desc = [t["description"] for t in j["result"]["themes"] if t["id"] == "ember"]
        check(f"[{writer}] replace=1 overwrites", st == 200 and desc == ["Replaced"], (st, desc))

        bad = [
            ("injection in value", dict(ember, colors={"bg": "red; } body { background: url(http://x) "}), "Not a valid color"),
            ("url() value", dict(ember, colors={"bg": "url(http://x)"}), "Not a valid color"),
            ("nested paren", dict(ember, colors={"bg": "rgb(1,2,3));x:y"}), "Not a valid color"),
            ("unknown token", dict(ember, colors={"background": "#fff"}), "Unknown color names"),
            ("unknown field", dict(ember, script="alert(1)"), "Unknown fields"),
            ("builtin name", dict(ember, name="Carbon"), "built-in"),
            ("no name", dict(ember, name=""), "needs a \"name\""),
            ("bad base", dict(ember, base="light"), "\"base\" must be"),
            ("wrong format", dict(ember, format="other/2"), "Unknown theme format"),
            ("empty colors", dict(ember, colors={}), "at least one color"),
            ("long name", dict(ember, name="x" * 41), "too long"),
        ]
        for label, doc, msg in bad:
            st, j, _ = req(s, "POST", "/themes", doc, G)
            check(f"[{writer}] reject {label}", st == 400 and msg in j["result"]["error"], (st, j))
        st, j, _ = req(s, "POST", "/themes", None, G, raw=b"{not json")
        check(f"[{writer}] reject invalid JSON", st == 400 and "valid JSON" in j["result"]["error"], (st, j))
        st, j, _ = req(s, "POST", "/themes", None, G, raw=b"x" * 5000)
        check(f"[{writer}] reject 5 KB body -> 413", st == 413, (st, j))
        st, j, _ = req(s, "POST", "/themes", None, {**G, "Content-Type": "text/plain"}, raw=b"{}")
        check(f"[{writer}] reject non-JSON content type -> 415", st == 415, (st, j))
        ok_vals = dict(ember, name="Values", colors={"bg": "#abc", "text": "#aabbccdd", "accent": "hsl(210 50% 40%)",
                                                      "accent-soft": "hsla(210, 50%, 40%, .2)", "--surface": "rgb(1 2 3 / 50%)"})
        st, j, _ = req(s, "POST", "/themes", ok_vals, G)
        saved = next((t for t in j["result"]["themes"] if t["id"] == "values"), {}) if st == 200 else {}
        check(f"[{writer}] accept hex3/hex8/hsl/hsla/rgb-slash and --prefix", st == 200 and saved.get("colors", {}).get("surface") == "rgb(1 2 3 / 50%)", (st, j))

        st, j, _ = req(s, "POST", "/select", {"id": "moss"}, G)
        check(f"[{writer}] set active moss", st == 200 and j["result"]["active"] == "moss", (st, j))
        st, j, _ = req(s, "GET", "/active")
        check(f"[{writer}] /active returns tokens", st == 200 and j["result"]["id"] == "moss" and j["result"]["theme"]["base"] == "carbon", (st, j))
        st, j, _ = req(s, "POST", "/select", {"id": "nope"}, G)
        check(f"[{writer}] set unknown active -> 404", st == 404, (st, j))
        st, j, _ = req(s, "POST", "/select", {"id": "carbon"}, G)
        check(f"[{writer}] set builtin active", st == 200 and j["result"]["active"] == "carbon", (st, j))

        st, body, h = req(s, "GET", "/themes/ember")
        check(f"[{writer}] download ember", st == 200 and body["name"] == "Ember" and "attachment" in h.get("Content-Disposition", ""), (st, h))
        st, j, _ = req(s, "GET", "/themes/..%2F..%2Fetc%2Fpasswd")
        check(f"[{writer}] path traversal -> 404", st == 404, (st, j))

        req(s, "POST", "/select", {"id": "moss"}, G)
        st, j, _ = req(s, "DELETE", "/themes/moss", None, G)
        check(f"[{writer}] delete active theme falls back to blue", st == 200 and j["result"]["active"] == "blue"
              and "moss" not in [t["id"] for t in j["result"]["themes"]], (st, j))
        st, j, _ = req(s, "DELETE", "/themes/carbon", None, G)
        check(f"[{writer}] cannot delete builtin", st == 400, (st, j))
        st, j, _ = req(s, "DELETE", "/themes/ember", None)
        check(f"[{writer}] delete without guard -> 403", st == 403, (st, j))

        with open(f"{tmp}/data/themes/broken.json", "w") as fh:
            fh.write("{oops")
        st, j, _ = req(s, "GET", "/state")
        check(f"[{writer}] broken file on disk is skipped", st == 200 and "broken" not in [t["id"] for t in j["result"]["themes"]], (st, j))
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
        p.terminate(); p.wait(5)
        os.unlink(flag)  # reboot wipes /run
        p, s = start(tmp, writer, extra)
        check(f"[{writer}] flag recreated on service start", os.path.exists(flag), os.listdir(tmp))
        st, j, _ = req(s, "POST", "/settings", {"open_new_ui": False}, G)
        check(f"[{writer}] turn off: flag removed", st == 200 and j["result"]["open_new_ui"] is False and not os.path.exists(flag), (st, j))
        leftovers = [f for f in os.listdir(tmp) if f.startswith(".ui-themes-")]
        check(f"[{writer}] no temp files left behind", not leftovers, leftovers)
    finally:
        p.terminate()
        p.wait(5)
    return p.stderr.read()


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

print("\nALL PASS" if fails == 0 else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
