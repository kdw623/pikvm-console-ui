#!/usr/bin/env python3
"""Checks the community themes in themes/ with the same rules the PiKVM uses when you upload one,
and writes themes/index.json, the list that every PiKVM and hub shows in Settings > Interface,
plus the README.md with a picture of every theme in themes/colors/ and themes/layouts/.

  python3 tests/check_themes.py

What it checks:
  * themes/ holds only colors/*.css, layouts/*.css, index.json and the README.md files. No other files, no other formats.
  * Every theme passes the theme service's own validation (the code in server/kvmd-ui-themes.py),
    is in the right folder for its @type, and has a name, author and version.
  * The file name ends with the theme's name: "Night Owl" -> colors/night-owl.css or layouts/night-owl-layout.css.
    Words in front are fine: "Win 95" is in retro-win-95.css.
  * No two themes in a folder have the same name.
  * A color theme and a layout theme with the same name are a pair. A color theme that goes with another
    layout says so with "@layout Win 95" in its header, and that layout has to exist.
"""
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEMES = os.path.join(ROOT, "themes")
FOLDERS = {"colors": "colors", "layouts": "layout"}

spec = importlib.util.spec_from_file_location("kvmd_ui_themes", os.path.join(ROOT, "server", "kvmd-ui-themes.py"))
svc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(svc)

problems = []
index = {"colors": [], "layouts": []}
wants = {}  # Color theme's id: the layout its @layout asks for
for dirpath, dirnames, filenames in os.walk(THEMES):
    rel_dir = os.path.relpath(dirpath, THEMES)
    for fname in sorted(filenames):
        rel = os.path.normpath(os.path.join(rel_dir, fname))
        if rel in ("README.md", "index.json", os.path.join("colors", "README.md"), os.path.join("layouts", "README.md")):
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
                text = fh.read()
            theme = svc.parse_theme_text(text)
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
        layout = re.search(r"^\s*\*\s*@layout\s+(.+?)\s*$", text.split("*/")[0], re.M)
        if layout and theme["kind"] == "colors":
            wants[theme["id"]] = layout.group(1)
        fields = ("id", "name", "author", "version", "description") + (("base", "colors") if theme["kind"] == "colors" else ())
        index[folder].append({"file": f"{folder}/{fname}", **{field: theme[field] for field in fields}})
    dirnames[:] = sorted(dirnames)

# Pairs: a color theme's "pair" is the id of its layout, a layout's is the id of the colors made with it
layouts = {theme["id"]: theme for theme in index["layouts"]}
for theme in index["colors"]:
    pair = svc.slugify(wants[theme["id"]]) if theme["id"] in wants else theme["id"]
    if pair in layouts:
        theme["pair"] = pair
        if pair == theme["id"]:
            layouts[pair]["pair"] = theme["id"]
    elif theme["id"] in wants:
        problems.append(f"{theme['file']}: \"@layout {wants[theme['id']]}\", but there's no such theme in layouts/")

if problems:
    print("Theme check failed:\n" + "\n".join("  - " + p for p in problems))
    sys.exit(1)
for themes in index.values():
    themes.sort(key=lambda theme: theme["name"].lower())
with open(os.path.join(THEMES, "index.json"), "w", encoding="utf-8") as fh:
    fh.write(json.dumps(index, indent="\t", ensure_ascii=False) + "\n")


def stem(theme):
    return os.path.basename(theme["file"])[:-4]


def section(theme, folder):
    """A theme in its folder's README: the title says if it's a pair, and the picture then shows both"""
    colors = {t["id"]: t for t in index["colors"]}
    other = (layouts if folder == "colors" else colors).get(theme.get("pair"))
    kind = ("color theme" if folder == "colors" else "layout theme")
    if other and other["id"] == theme["id"]:
        title = f"{theme['name']} (pair: color theme + layout theme)"
        note = f"The picture shows both. Files: [`{theme['file']}`](../{theme['file']}) and [`{other['file']}`](../{other['file']})"
    elif other:
        title = f"{theme['name']} ({kind}, goes with the {other['name']} layout)"
        note = f"The picture shows both. Files: [`{theme['file']}`](../{theme['file']}) and [`{other['file']}`](../{other['file']})"
    else:
        title = f"{theme['name']} ({kind})"
        note = f"File: [`{theme['file']}`](../{theme['file']})"
    picture = stem(theme if folder == "colors" or not other else other) + ".jpg"
    if os.path.exists(os.path.join(ROOT, "docs", "screenshots", "themes", picture)):
        shown = f"![{title}](../../docs/screenshots/themes/{picture})"
    else:
        shown = "*No picture yet.*"
    return f"## {title}\n\n{theme['description']}\n\n{shown}\n\n{note}\n"


INTRO = {
    "colors": "# Color themes\n\nA color theme changes only the colors. To use one, open **Settings → Interface** on your PiKVM or hub and pick it from the **Color theme** list. "
              "If it's one of a pair, pick the layout with the same name too.\n",
    "layouts": "# Layout themes\n\nA layout theme changes everything but the colors. To use one, open **Settings → Interface** on your PiKVM or hub and pick it from the **Layout theme** list. "
               "If it's one of a pair, pick the colors with the same name too. Any layout works with any colors.\n",
}
for (folder, themes) in index.items():
    with open(os.path.join(THEMES, folder, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("<!-- Written by tests/check_themes.py. Don't edit it, change the themes. -->\n" + "\n".join([INTRO[folder], *(section(theme, folder) for theme in themes)]))
print(f"All {sum(map(len, index.values()))} themes are OK. themes/index.json and the folders' README.md files list them.")
