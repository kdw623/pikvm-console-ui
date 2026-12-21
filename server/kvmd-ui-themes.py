#!/usr/bin/env python3
# ========================================================================== #
#  PiKVM Console UI - theme service                                          #
#  Author: Kristopher Warnock                                                #
#  License: GPLv3 (part of pikvm-console-ui, derived from PiKVM kvmd)        #
# ========================================================================== #
"""
Stores console themes uploaded from the web UI and tells every browser which
theme is active.

  * Listens on a unix socket. kvmd-nginx proxies /ui-themes/ to it through the
    "ui-themes" extra, after kvmd has checked the PiKVM login.
  * Themes live on PiKVM's persistent storage partition (PST), which stays
    read-only. Writes go through `kvmd-pstrun`, which makes it writable only
    for the duration of one command. The root filesystem is never touched.
  * A theme is a small JSON file of color values. Every value is checked
    against a strict pattern, so a theme can only ever change colors.

API (paths as seen by this service; the browser uses /ui-themes/<path>):
  GET    /state            all custom themes, the active theme, storage status
  GET    /active           the active theme only (no login needed: login page)
  GET    /themes/<id>      download one theme as a .json file
  POST   /themes[?replace=1]   upload a theme (JSON body)
  DELETE /themes/<id>      delete a custom theme
  POST   /select           {"id": "<theme id>"} make a theme active
  POST   /settings         {"open_new_ui": true|false} the "Open this interface by default" switch

"Open this interface by default" is kept in settings.json (persistent) and mirrored into a flag file
in /run/kvmd. The ui-themes extra makes kvmd-nginx redirect / and /login/ to the Console UI while that
file exists (?classic=1 skips it). /run is wiped at boot, and this service recreates the flag on start.
Changing requests must carry the header "X-UI-Themes: 1" (blocks cross-site forms).
"""

import argparse
import http.server
import json
import os
import re
import shutil
import signal
import socketserver
import subprocess
import sys
import tempfile
import urllib.parse


FORMAT = "pikvm-console-ui-theme/1"
BUILTIN_IDS = ("blue", "carbon")
BASES = ("blue", "carbon")
TOKENS = (
    "bg", "topbar", "panel", "surface", "surface-2", "surface-3",
    "border", "border-strong", "text", "text-dim", "text-faint",
    "accent", "accent-hover", "accent-fg", "accent-text", "accent-soft", "accent-border",
    "label", "danger", "danger-soft", "ok", "warn", "kbd-bg", "kbd-border", "track",
)
# Hex colors, or rgb()/rgba()/hsl()/hsla() made of numbers only. No ; } ( url etc. can get through.
VALUE_RE = re.compile(r"^(#[0-9a-fA-F]{3,4}|#[0-9a-fA-F]{6}|#[0-9a-fA-F]{8}|(rgb|rgba|hsl|hsla)\([0-9.%\s,/+\-deg]{1,60}\))$")
TEXT_LIMITS = {"name": 40, "author": 60, "version": 20, "description": 200}
MAX_BODY = 4096  # kvmd-nginx caps request bodies at 4 KB (also for the login check), so keep under it
MAX_THEMES = 50


class ThemeError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# ===== Validation =============================================================
def clean_text(value, field):
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        raise ThemeError(f"\"{field}\" must be text")
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value)).strip()
    if len(value) > TEXT_LIMITS[field]:
        raise ThemeError(f"\"{field}\" is too long (max {TEXT_LIMITS[field]} characters)")
    return value


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32].strip("-")
    return slug or "theme"


def validate_theme(data):
    if not isinstance(data, dict):
        raise ThemeError("A theme file must be a JSON object")
    fmt = data.get("format", FORMAT)
    if fmt != FORMAT:
        raise ThemeError(f"Unknown theme format {str(fmt)[:60]!r} (expected {FORMAT!r})")
    unknown = sorted(set(data) - {"format", "id", "name", "author", "version", "description", "base", "colors"})
    if unknown:
        raise ThemeError("Unknown fields: " + ", ".join(unknown[:8]))

    theme = {field: clean_text(data.get(field), field) for field in TEXT_LIMITS}
    if not theme["name"]:
        raise ThemeError("The theme needs a \"name\"")
    theme["id"] = slugify(theme["name"])
    if theme["id"] in BUILTIN_IDS:
        raise ThemeError(f"\"{theme['name']}\" is the name of a built-in theme. Pick another name.")

    base = data.get("base", "blue")
    if base not in BASES:
        raise ThemeError("\"base\" must be one of: " + ", ".join(BASES))
    theme["base"] = base

    colors = data.get("colors", {})
    if not isinstance(colors, dict) or not colors:
        raise ThemeError("The theme needs a \"colors\" object with at least one color")
    out = {}
    bad_names = []
    bad_values = []
    for key, value in colors.items():
        name = str(key)[2:] if str(key).startswith("--") else str(key)
        if name not in TOKENS:
            bad_names.append(str(key)[:30])
        elif not isinstance(value, str) or not VALUE_RE.match(value.strip()):
            bad_values.append(name)
        else:
            out[name] = value.strip()
    if bad_names:
        raise ThemeError("Unknown color names: " + ", ".join(bad_names[:8]) + ". Allowed: " + ", ".join(TOKENS))
    if bad_values:
        raise ThemeError("Not a valid color (use #hex, rgb(), rgba(), hsl() or hsla()): " + ", ".join(bad_values[:8]))
    theme["colors"] = {name: out[name] for name in TOKENS if name in out}
    theme["format"] = FORMAT
    return theme


def theme_file_doc(theme):
    return {key: theme[key] for key in ("format", "name", "author", "version", "description", "base", "colors")}


# ===== Storage ================================================================
class Store:
    def __init__(self, data_dir, writer, tmp_dir, pstrun, flag_file):
        self.data_dir = data_dir
        self.themes_dir = os.path.join(data_dir, "themes")
        self.active_path = os.path.join(data_dir, "active.json")
        self.settings_path = os.path.join(data_dir, "settings.json")
        self.flag_file = flag_file
        self.writer = writer
        self.tmp_dir = tmp_dir
        self.pstrun = pstrun

    # --- reading
    def status(self):
        if not os.path.isdir(self.themes_dir):
            return (False, f"Theme storage folder is missing ({self.themes_dir}). Run install.sh again.")
        if self.writer == "pstrun":
            if not shutil.which(self.pstrun):
                return (False, "kvmd-pstrun is not available, so themes can't be saved.")
            if os.stat(self.themes_dir).st_uid != os.getuid():
                return (False, "This service doesn't own the theme storage folder. Run install.sh again.")
            return (True, "")
        if not os.access(self.themes_dir, os.W_OK):
            return (False, "Theme storage folder is read-only.")
        return (True, "")

    def list_themes(self):
        themes = []
        if os.path.isdir(self.themes_dir):
            for fname in sorted(os.listdir(self.themes_dir)):
                if not fname.endswith(".json") or fname.startswith("."):
                    continue
                path = os.path.join(self.themes_dir, fname)
                try:
                    with open(path, encoding="utf-8") as fh:
                        theme = validate_theme(json.load(fh))
                    if theme["id"] != fname[:-5]:
                        continue
                    theme["updated"] = int(os.stat(path).st_mtime)
                    themes.append(theme)
                except Exception as ex:  # A broken file must not break the list
                    log(f"Skipping theme file {fname}: {ex}")
        themes.sort(key=lambda t: t["name"].lower())
        return themes

    def get_theme(self, theme_id):
        for theme in self.list_themes():
            if theme["id"] == theme_id:
                return theme
        return None

    def active_id(self, themes=None):
        try:
            with open(self.active_path, encoding="utf-8") as fh:
                active = json.load(fh).get("id", "blue")
        except Exception:
            return "blue"
        if active in BUILTIN_IDS:
            return active
        themes = self.list_themes() if themes is None else themes
        return active if any(t["id"] == active for t in themes) else "blue"

    # --- writing
    def _run(self, cmd):
        if self.writer == "pstrun":
            cmd = [self.pstrun, "--"] + cmd
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, text=True)
        except subprocess.TimeoutExpired:
            raise ThemeError("Saving timed out (persistent storage didn't respond)", 503)
        if proc.returncode != 0:
            log(f"Command failed ({proc.returncode}): {cmd}\n{proc.stderr.strip()}")
            raise ThemeError("Couldn't write to persistent storage. Check: journalctl -u kvmd-ui-themes", 503)

    def write_json(self, dest, doc):
        writable, reason = self.status()
        if not writable:
            raise ThemeError(reason, 503)
        fd, tmp = tempfile.mkstemp(prefix=".ui-themes-", suffix=".json", dir=self.tmp_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent="\t", ensure_ascii=False)
                fh.write("\n")
            os.chmod(tmp, 0o644)
            self._run(["/usr/bin/install", "-m", "0644", tmp, dest])
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def save_theme(self, theme, replace):
        themes = self.list_themes()
        exists = any(t["id"] == theme["id"] for t in themes)
        if exists and not replace:
            raise ThemeError(f"A theme named \"{theme['name']}\" already exists", 409)
        if not exists and len(themes) >= MAX_THEMES:
            raise ThemeError(f"Too many themes (max {MAX_THEMES}). Delete one first.", 409)
        self.write_json(os.path.join(self.themes_dir, theme["id"] + ".json"), theme_file_doc(theme))

    def delete_theme(self, theme_id):
        if theme_id in BUILTIN_IDS:
            raise ThemeError("Built-in themes can't be deleted")
        if self.get_theme(theme_id) is None:
            raise ThemeError("No such theme", 404)
        writable, reason = self.status()
        if not writable:
            raise ThemeError(reason, 503)
        # If it was the active theme, active_id() falls back to "blue" on its own.
        self._run(["/usr/bin/rm", "-f", os.path.join(self.themes_dir, theme_id + ".json")])

    def set_active(self, theme_id):
        if theme_id not in BUILTIN_IDS and self.get_theme(theme_id) is None:
            raise ThemeError("No such theme", 404)
        self.write_json(self.active_path, {"id": theme_id})

    # --- "Open this interface by default"
    def open_new_ui(self):
        try:
            with open(self.settings_path, encoding="utf-8") as fh:
                return (json.load(fh).get("open_new_ui") is True)
        except Exception:
            return False

    def set_open_new_ui(self, enabled):
        self.write_json(self.settings_path, {"open_new_ui": bool(enabled)})
        self.sync_flag()

    def sync_flag(self):
        if not self.flag_file:
            return
        try:
            if self.open_new_ui():
                with open(self.flag_file, "w") as fh:
                    fh.write("1\n")
                os.chmod(self.flag_file, 0o644)
            elif os.path.exists(self.flag_file):
                os.unlink(self.flag_file)
        except OSError as ex:
            log(f"Couldn't update {self.flag_file}: {ex}")
            raise ThemeError("Saved, but couldn't switch the redirect on or off right now. Check: journalctl -u kvmd-ui-themes", 500)


# ===== HTTP ===================================================================
class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "kvmd-ui-themes"
    sys_version = ""
    timeout = 15

    def address_string(self):
        return "nginx"

    def log_message(self, fmt, *args):
        log("%s %s" % (self.command or "-", fmt % args))

    def log_request(self, code="-", size="-"):
        if isinstance(code, int) and code >= 400:
            super().log_request(code, size)

    @property
    def store(self):
        return self.server.store

    # --- helpers
    def _send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _ok(self, result):
        self._send(200, json.dumps({"ok": True, "result": result}, ensure_ascii=False))

    def _error(self, status, message):
        self._send(status, json.dumps({"ok": False, "result": {"error": message}}, ensure_ascii=False))

    def _state(self):
        themes = self.store.list_themes()
        writable, reason = self.store.status()
        return {"format": FORMAT, "active": self.store.active_id(themes), "themes": themes,
                "writable": writable, "reason": reason, "tokens": list(TOKENS),
                "open_new_ui": self.store.open_new_ui()}

    def _route(self):
        url = urllib.parse.urlsplit(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        return (parts, urllib.parse.parse_qs(url.query))

    def _read_json(self):
        if "json" not in self.headers.get("Content-Type", ""):
            raise ThemeError("Expected Content-Type: application/json", 415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ThemeError("Bad Content-Length")
        if length > MAX_BODY:
            raise ThemeError("Theme file is too big (max 4 KB). Remove the description or extra spaces.", 413)
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            return json.loads(raw.decode("utf-8-sig") or "null")
        except (UnicodeDecodeError, json.JSONDecodeError) as ex:
            raise ThemeError(f"That file isn't valid JSON ({ex})")

    def _guard(self):
        if self.headers.get("X-UI-Themes") != "1":
            raise ThemeError("Missing X-UI-Themes header", 403)

    def _handle(self, method):
        try:
            (parts, query) = self._route()
            if method in ("GET", "HEAD"):
                if parts == ["state"]:
                    return self._ok(self._state())
                if parts == ["active"]:
                    themes = self.store.list_themes()
                    active = self.store.active_id(themes)
                    theme = next((t for t in themes if t["id"] == active), None)
                    return self._ok({"id": active, "theme": theme})
                if len(parts) == 2 and parts[0] == "themes":
                    theme = self.store.get_theme(parts[1])
                    if theme is None:
                        raise ThemeError("No such theme", 404)
                    body = json.dumps(theme_file_doc(theme), indent="\t", ensure_ascii=False) + "\n"
                    return self._send(200, body, extra={"Content-Disposition": f"attachment; filename=\"{theme['id']}.json\""})
            elif method == "POST":
                self._guard()
                if parts == ["themes"]:
                    theme = validate_theme(self._read_json())
                    replace = query.get("replace", ["0"])[0] in ("1", "true")
                    self.store.save_theme(theme, replace)
                    log(f"Saved theme {theme['id']!r} ({theme['name']})")
                    return self._ok({"saved": theme["id"], **self._state()})
                if parts == ["select"]:
                    body = self._read_json()
                    theme_id = str((body or {}).get("id", "")) if isinstance(body, dict) else ""
                    self.store.set_active(theme_id)
                    log(f"Active theme is now {theme_id!r}")
                    return self._ok(self._state())
                if parts == ["settings"]:
                    body = self._read_json()
                    if not isinstance(body, dict) or not isinstance(body.get("open_new_ui"), bool):
                        raise ThemeError("Expected {\"open_new_ui\": true or false}")
                    self.store.set_open_new_ui(body["open_new_ui"])
                    log("Open the Console UI by default: " + ("on" if body["open_new_ui"] else "off"))
                    return self._ok(self._state())
            elif method == "DELETE":
                self._guard()
                if len(parts) == 2 and parts[0] == "themes":
                    self.store.delete_theme(parts[1])
                    log(f"Deleted theme {parts[1]!r}")
                    return self._ok(self._state())
            raise ThemeError("Not found", 404)
        except ThemeError as ex:
            self._error(ex.status, str(ex))
        except Exception as ex:  # pragma: no cover
            log(f"Unhandled error: {ex!r}")
            self._error(500, "Internal error in the theme service")

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_POST(self):
        self._handle("POST")

    def do_DELETE(self):
        self._handle("DELETE")


class Server(socketserver.UnixStreamServer):
    allow_reuse_address = True

    def __init__(self, path, store, mode):
        self.store = store
        if os.path.exists(path):
            os.unlink(path)
        super().__init__(path, Handler)
        os.chmod(path, mode)


def main():
    parser = argparse.ArgumentParser(description="PiKVM Console UI theme service")
    parser.add_argument("--socket", default="/run/kvmd/ui-themes.sock")
    parser.add_argument("--socket-mode", default="660", help="octal permissions for the socket")
    parser.add_argument("--data-dir", default="/var/lib/kvmd/pst/data/ui-themes")
    parser.add_argument("--writer", choices=("pstrun", "direct"), default="pstrun",
                        help="pstrun = write through kvmd-pstrun (PiKVM); direct = plain file writes (testing)")
    parser.add_argument("--pstrun", default="kvmd-pstrun")
    parser.add_argument("--tmp-dir", default=None, help="where to stage files before writing (default: next to the socket)")
    parser.add_argument("--flag-file", default="/run/kvmd/ui-open-new",
                        help="exists while \"Open this interface by default\" is on (kvmd-nginx checks it); empty = off")
    args = parser.parse_args()

    tmp_dir = args.tmp_dir or os.path.dirname(args.socket)
    store = Store(args.data_dir, args.writer, tmp_dir, args.pstrun, args.flag_file)
    try:
        store.sync_flag()
    except ThemeError:
        pass  # Already logged; the service still serves themes
    server = Server(args.socket, store, int(args.socket_mode, 8))
    writable, reason = store.status()
    log(f"Listening on {args.socket}; themes in {args.data_dir}; " + ("writable" if writable else f"read-only: {reason}"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # systemd stop: clean up the socket
    try:
        server.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        server.server_close()
        try:
            os.unlink(args.socket)
        except OSError:
            pass


if __name__ == "__main__":
    main()
