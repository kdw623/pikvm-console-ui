#!/usr/bin/env python3
"""Takes the picture of each theme for the READMEs in themes/colors/ and themes/layouts/.

  python3 tests/theme_pictures.py <kvmd web>                  # themes that don't have a picture yet
  python3 tests/theme_pictures.py <kvmd web> tube-amp ember   # these ones (names of files in themes/, without .css)

Run tests/check_themes.py first: it says which color theme and layout theme belong together.
Needs the same things as tests/test_ui.py, plus Pillow.
"""
import io
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from test_ui import Env, Page, REPO  # noqa: E402

OUT = REPO / "docs/screenshots/themes"
CSS = {"content-type": "text/css", "x-ui-themes": "1"}
JSON = {"content-type": "application/json", "x-ui-themes": "1"}


def main():
    (web, only) = (Path(sys.argv[1]), sys.argv[2:])
    index = json.loads((REPO / "themes/index.json").read_text(encoding="utf-8"))
    layouts = {theme["id"]: theme for theme in index["layouts"]}
    # One picture for each color theme, with its layout, and one for each layout without colors of its own
    shots = {Path(theme["file"]).stem: (theme, layouts.get(theme.get("pair"))) for theme in index["colors"]}
    shots.update({Path(theme["file"]).stem: (None, theme) for theme in index["layouts"] if not theme.get("pair")})

    # The remote computer's screen, cut out of an existing screenshot
    desk = io.BytesIO()
    Image.open(REPO / "docs/screenshots/console-blue.png").convert("RGB").crop((0, 45, 1296, 774)).save(desk, "PNG")
    env = Env(web, None)
    for (name, themes) in shots.items():
        if (name not in only if only else (OUT / f"{name}.jpg").exists()):
            continue
        env.reset()
        for (theme, select) in zip(themes, ("/select", "/select-layout")):
            if theme:
                (status, body, _) = env.themes("POST", "/upload", (REPO / "themes" / theme["file"]).read_bytes(), CSS)
                assert status == 200, body
                env.themes("POST", select, json.dumps({"id": theme["id"]}).encode(), JSON)
        page = Page(env, path="/robots.txt", size=(1500, 800))
        page.ctx.route("**/streamer/stream**", lambda route: route.fulfill(body=desk.getvalue(), content_type="image/png"))
        page.pg.goto(env.base + "/ui/kvm/")
        page.pg.wait_for_timeout(2300)
        page.settings("video")
        page.pg.mouse.move(300, 400)
        page.pg.wait_for_timeout(500)
        OUT.mkdir(parents=True, exist_ok=True)
        Image.open(io.BytesIO(page.pg.screenshot())).convert("RGB").resize((1200, 640), Image.LANCZOS).save(OUT / f"{name}.jpg", quality=84)
        print(OUT / f"{name}.jpg", *page.errors)
        page.ctx.close()
    env.close()


if __name__ == "__main__":
    main()
