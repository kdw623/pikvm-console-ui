#!/usr/bin/env python3
"""Checks the community themes in themes/ with the same rules the PiKVM uses when you upload one,
and writes themes/index.json, the list that every PiKVM and hub shows in Settings > Interface.

  python3 tests/check_themes.py

What it checks:
  * themes/ holds only README.md, index.json, colors/*.css and layouts/*.css. No other files, no other formats.
  * Every theme passes the theme service's own validation (the code in server/kvmd-ui-themes.py),
    is in the right folder for its @type, and has a name, author and version.
  * The file name ends with the theme's name: "Night Owl" -> colors/night-owl.css or layouts/night-owl-layout.css.
    Words in front are fine: "Win 95" is in retro-win-95.css.
  * No two themes in a folder have the same name.
"""
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEMES = os.path.join(ROOT, "themes")
FOLDERS = {"colors": "colors", "layouts": "layout"}

spec = importlib.util.spec_from_file_location("kvmd_ui_themes", os.path.join(ROOT, "server", "kvmd-ui-themes.py"))
svc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(svc)

problems = []
index = {"colors": [], "layouts": []}
for dirpath, dirnames, filenames in os.walk(THEMES):
    rel_dir = os.path.relpath(dirpath, THEMES)
    for fname in sorted(filenames):
        rel = os.path.normpath(os.path.join(rel_dir, fname))
        if rel in ("README.md", "index.json"):
            continue
        folder = rel_dir.split(os.sep)[0]
        if folder not in FOLDERS or rel_dir != folder:
            problems.append(f"{rel}: themes go straight into themes/colors/ or themes/layouts/")
            continue
        if not fname.endswith(".css"):
            problems.append(f"{rel}: only .css files are allowed in themes/")
            continue
        path = os.path.join(dirpath, fname)
        if os.path.getsize(path) > svc.MAX_BODY:
            problems.append(f"{rel}: too big (max {svc.MAX_BODY // 1024} KB)")
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                theme = svc.parse_theme_text(fh.read())
        except UnicodeDecodeError:
            problems.append(f"{rel}: must be UTF-8 text")
            continue
        except svc.ThemeError as ex:
            problems.append(f"{rel}: {ex}")
            continue
        if theme["kind"] != FOLDERS[folder]:
            problems.append(f"{rel}: it says @type {theme['kind']}, so it belongs in themes/{'colors' if theme['kind'] == 'colors' else 'layouts'}/")
        expected = svc.theme_filename(theme)
        if fname != expected and not fname.endswith("-" + expected):
            problems.append(f"{rel}: name the file {expected} to match \"@name {theme['name']}\"")
        if any(other["id"] == theme["id"] for other in index[folder]):
            problems.append(f"{rel}: there's already a theme named {theme['name']!r} in {folder}/")
        for field in ("author", "version"):
            if not theme.get(field):
                problems.append(f"{rel}: add \"@{field}\" to the header comment")
        fields = ("id", "name", "author", "version", "description") + (("base", "colors") if theme["kind"] == "colors" else ())
        index[folder].append({"file": f"{folder}/{fname}", **{field: theme[field] for field in fields}})
    dirnames[:] = sorted(dirnames)

if problems:
    print("Theme check failed:\n" + "\n".join("  - " + p for p in problems))
    sys.exit(1)
for themes in index.values():
    themes.sort(key=lambda theme: theme["name"].lower())
with open(os.path.join(THEMES, "index.json"), "w", encoding="utf-8") as fh:
    fh.write(json.dumps(index, indent="\t", ensure_ascii=False) + "\n")
print(f"All {sum(map(len, index.values()))} themes are OK, and themes/index.json lists them.")
