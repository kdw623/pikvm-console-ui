# PiKVM Console UI

[![Latest release](https://img.shields.io/github/v/release/kdw623/pikvm-console-ui)](https://github.com/kdw623/pikvm-console-ui/releases/latest) [![Downloads](https://img.shields.io/github/downloads/kdw623/pikvm-console-ui/total)](https://github.com/kdw623/pikvm-console-ui/releases)

A redesigned web interface for [PiKVM](https://pikvm.org), with a cleaner console, a real phone layout, a terminal tab and uploadable themes. It installs **next to** the stock interface and changes nothing stock, so the classic UI is always one click away and one command removes it.

> **Unofficial.** This is a community project by Kristopher Warnock. It's not made or supported by the PiKVM team, so please don't send them bug reports about it. Open an issue here instead.

![Console, Blue theme](docs/screenshots/console-blue.png)

| Carbon theme | Ember theme (uploaded) |
|---|---|
| ![Carbon](docs/screenshots/console-carbon.png) | ![Ember](docs/screenshots/console-ember.png) |

| Phone, with the compact keyboard | Color theme menu |
|---|---|
| <img src="docs/screenshots/phone-keyboard.png" width="300"> | ![Theme menu](docs/screenshots/theme-menu.png) |

| Cyberpunk theme | Green Screen theme |
|---|---|
| ![Cyberpunk](docs/screenshots/console-cyberpunk.png) | ![Green Screen](docs/screenshots/console-green-screen.png) |

| Win 95 theme | Mac 7.5 theme |
|---|---|
| ![Win 95](docs/screenshots/console-retro-win-95.png) | ![Mac 7.5](docs/screenshots/console-retro-mac-7-5.png) |

| Tube Amp theme | Legally PiKVM theme |
|---|---|
| ![Tube Amp](docs/screenshots/themes/tube-amp.jpg) | ![Legally PiKVM](docs/screenshots/themes/legally-pikvm.jpg) |

Pictures of every theme: **[color themes](themes/colors/README.md)** · **[layout themes](themes/layouts/README.md)**

More: [Compact layout theme](docs/screenshots/console-compact.png) · [device home](docs/screenshots/home.png) · [sign in](docs/screenshots/sign-in.png) · [terminal tab](docs/screenshots/terminal-tab.png)

## Features

- **Console:** a top bar with host status, resolution, fps and stream mode, plus screenshot, full screen, Terminal, Power, Settings and Account.
- **Tool panel** (collapsible): Keys (shortcuts, SysRq, on-screen keyboard), Text (send text to the host, read the screen with OCR), Macros and Drive.
- **Saved macros:** record keys, mouse and power buttons, give it a name, and play it later from any browser. Macros are kept on the PiKVM as plain text, so don't record passwords.
- **Windows, Mac or Linux:** pick the computer the PiKVM controls at the top of the Keys panel. Shortcuts change to match (Ctrl+Alt+Del or Force Quit ⌘⌥Esc, Win+L or Super+L, Win+Shift+S or ⌃⇧⌘4 to screenshot an area, ⌘Tab, Spotlight, a terminal, text consoles, Magic SysRq on Linux), and the on-screen keyboards relabel and reorder their modifier keys (Ctrl Opt Cmd on a Mac, Super on Linux). The pick is saved for the whole PiKVM.
- **Terminal tab:** switch between Console and Terminal without losing the shell session. A live preview of the remote computer sits beside the terminal.
- **Phones:** the video stays pinned at the top. A keyboard dock lets you type with the phone's own keyboard straight into the host, and a compact full keyboard sized for a phone is one tap away. There's also a mouse dock with big Left / Mid / Right buttons.
- **Themes:** plain `.css` files of two kinds you can mix: **color themes** (colors only) and **layout themes** (any CSS, with the risky parts blocked). Blue, Carbon and the Standard layout are built in. The [community themes](themes/) are listed right in Settings → Interface, one tap to add: animated Cyberpunk and Green Screen (falling code), Win 95, Win XP, Mac 7.5 and Mac OS X, a tube amp with knobs that turn, a launch console, a BIOS and [more](themes/colors/README.md). Or upload your own, or let **Surprise me** pick one. Your picks apply to every browser that opens the PiKVM.
- **Open by default (optional):** one switch makes your PiKVM's address open this interface instead of the classic one.
- **Host power:** confirmations appear in the panel, and they work with touch.

## Compatibility

- Built and tested against **kvmd 4.246** on a **PiKVM v3**. Other kvmd versions will probably work. The installer warns about a version mismatch, and the page shows a notice after a kvmd update.
- Uploading themes and saving macros need PiKVM's persistent storage partition (PST, standard on current PiKVM OS images). Without it, everything else still works.
- Nothing stock is modified. The classic interface stays at `/kvm/`.

## Install

On the PiKVM, as root (SSH in, or use the web terminal and run `su -`):

```sh
cd /tmp && rm -rf pikvm-console-ui
curl -fsSL https://github.com/kdw623/pikvm-console-ui/releases/latest/download/pikvm-console-ui.tar.gz | tar xz
pikvm-console-ui/install.sh
```

Then open `https://<your-pikvm>/ui/`.

## Update

The installer adds a `pikvm-console-ui` command, so after the first install you never need the long command again:

```sh
pikvm-console-ui update      # get the latest release and install it
pikvm-console-ui version     # what's installed, and what's the latest
```

When a newer version is out, the gear gets a dot and Settings → System shows the command to run. For that, your browser (not the PiKVM) asks GitHub for the latest version number once a day. You can turn it off there.

Updates keep your uploaded themes, your saved macros, your theme picks and the "open by default" setting.

## Uninstall

```sh
pikvm-console-ui uninstall
```

This removes the pages, the theme service, its web server hook and the `pikvm-console-ui` command. Uploaded themes and saved macros stay on the storage partition, and the uninstaller prints the command to delete them.

## Open the new interface by default

Settings → Interface → **Open this interface by default**. While it's on, your PiKVM's address (`/`) and the stock sign-in page redirect to `/ui/` and the new sign-in page, for every browser. Turn it off and they behave exactly as stock again.

- The classic console at `/kvm/` is never redirected.
- Adding `?classic=1` skips the redirect once: `/?classic=1` for the stock home page, `/login/?classic=1` for the stock sign-in page.
- To turn it off without the UI, run `rm /run/kvmd/ui-open-new` over SSH. That lasts until the next reboot. The switch or `install.sh uninstall` turns it off for good.

## Themes

Themes are plain `.css` files with a header comment, in two kinds. You pick one of each in **Settings → Interface**, so any colors go with any layout:

- **Color themes** (`@type colors`): exactly one `:root { }` block of the UI's 25 color variables. Every value must be a color, so a color theme can't change anything else, which makes it safe to use from anyone.
- **Layout themes** (`@type layout`): any CSS, such as sizes, spacing, fonts and hiding things. `url()`, `@import`, `image-set()`, `src()`, backslash escapes and `<` are blocked, so a layout theme can't load anything from the network or leak what you type. A bad one can still make the page look broken; pick the **Standard** layout to undo it.

```css
/*
 * @name Ember
 * @author Kristopher Warnock
 * @version 1.0
 * @description Warm charcoal with an orange accent.
 * @type colors
 * @base blue
 */
:root {
	--bg: #0f0c0a;
	--surface: #1e1814;
	--accent: #e8742c;
	--text: #efe7e1;
}
```

The theme lists in **Settings → Interface** also show the **[community themes](themes/)**. They come straight from this repo, so new and updated themes show up without updating anything else. Pick one to add it. If a newer version of one you have comes out, it gets an update button. Your browser (not the PiKVM) gets the list from GitHub, and only when you open one of the theme lists or use **Surprise me**. Without internet you still have the themes you added before.

**Surprise me** switches to a random theme. Colors and layouts that were made for each other always come together, and no look repeats until you've seen them all. It picks from the themes you have and the community ones, and adds the one it picks.

To make one, use **Color template** (every color currently on screen) or **Layout template** (a commented starter) in Settings → Interface, edit it, and upload it with **Upload theme**. Files can be up to 64 KB, and a theme with the same name offers to replace the old one. Color themes in the `.json` format from 0.4 still upload.

The full rules, the list of color variables and how to add yours to the repo are in the **[community themes folder](themes/)**. Pull requests are checked automatically.

## How it works

kvmd's own JavaScript does all the device work: the stream, keyboard and mouse, power, virtual drive, macros and OCR. Those modules find their controls by element id. This UI is a set of new pages that put those same ids into a new layout, and a small glue script (`share/ui/console.js`) handles only the new chrome. `build.py` checks that every id the stock code looks up exists exactly once.

The theme service, `server/kvmd-ui-themes.py`, is a small Python service with no extra packages. It runs as the `kvmd` user on `/run/kvmd/ui-themes.sock` and plugs into kvmd-nginx as a kvmd "extra":

- kvmd-nginx proxies `/ui-themes/` to it after checking the PiKVM login. Only `GET /ui-themes/active` (the active colors and layout CSS) is public, for the sign-in page.
- Uploads (up to 64 KB) are bigger than kvmd-nginx's 4 KB body limit, which also applies to its login check. So `/ui-themes/upload` and `/ui-themes/macros/save` (up to 2 MB) skip nginx's check, and the service asks kvmd's own `/auth/check` with the browser's cookie or auth headers before it saves anything. If kvmd can't be reached, the upload is refused.
- Themes and settings are written through `kvmd-pstrun`, which makes the storage partition writable for just that one command. The root filesystem stays read-only.
- Macros use kvmd's own recorder: saving catches its "Export script" file, and playing hands the saved file to its "Import script".
- Requests that change anything need an `X-UI-Themes: 1` header, which cross-site forms can't send.
- The "open by default" switch is mirrored into `/run/kvmd/ui-open-new`. The extra's `location = /` and `location = /login/` redirect while that file exists, and otherwise do exactly what kvmd's own locations do.
- Before reloading the web server, the installer tests the complete kvmd-nginx config. If the test fails, it backs the theme service out and leaves the web interface as it was.

What goes where:

| What | Where |
|---|---|
| Web pages | `/usr/share/kvmd/web/ui`, `/usr/share/kvmd/web/share/ui` |
| Theme service | `/usr/local/lib/pikvm-console-ui/kvmd-ui-themes.py`, unit `kvmd-ui-themes.service` |
| Update command | `/usr/local/bin/pikvm-console-ui`, plus a copy of `install.sh` and `VERSION` in `/usr/local/lib/pikvm-console-ui/` |
| Web server hook | `/usr/share/kvmd/extras/ui-themes/` |
| Uploaded themes, saved macros and settings (open by default, Windows/Mac/Linux) | `/var/lib/kvmd/pst/data/ui-themes/` (persistent storage partition) |
| "Open by default" flag | `/run/kvmd/ui-open-new` |

The package manager doesn't own any of these, so `pikvm-update` leaves them alone. If they ever disappear, run the installer again.

## Repository layout

| Path | What |
|---|---|
| `src/` | Page templates (`console.html`, `home.html`, `login.html`) and the icon sprite |
| `share/ui/` | Stylesheets and scripts, installed as they are |
| `web/` | Pages generated by `build.py` from `src/`, committed so the repo installs without building |
| `server/` | The theme service, its systemd unit and the kvmd-nginx extra |
| `bin/` | The `pikvm-console-ui` command (update, version, uninstall) |
| `themes/` | Community themes: `colors/` and `layouts/`, plus `index.json`, the list every PiKVM and hub shows (see its README) |
| `tests/` | Theme service tests, screen tests and the community theme checker |
| `.github/workflows/` | Runs the tests on pull requests, and publishes releases |
| `install.sh` | Installer and uninstaller |

## Building and testing

The templates pull stock elements (the stream window, keyboards, the about dialog) out of kvmd's `kvm/index.html`, so building needs a copy of kvmd's web folder. The PiKVM's own `/usr/share/kvmd/web` works:

```sh
python3 build.py /usr/share/kvmd/web web/
```

In `src/console.html`, `{{stock id}}` pulls a stock element from `kvm/index.html` verbatim, `{{ic name}}` inserts an icon, and `{{tg id}}` inserts a toggle switch.

Tests (any Linux machine with Python 3, no PiKVM needed):

```sh
python3 tests/test_themes_service.py   # the theme service, over its socket
python3 tests/check_themes.py          # every file in themes/, and rewrites the lists and picture pages
python3 tests/test_ui.py <kvmd web>    # the pages in a real browser (needs Chrome, playwright and beautifulsoup4)
```

`<kvmd web>` is `web/` in a clone of [pikvm/kvmd](https://github.com/pikvm/kvmd) or a copy of the PiKVM's `/usr/share/kvmd/web`. Add `--shots DIR` to save screenshots.

## Branches and releases

- `main` is where work happens. When a version is ready, `stable` is moved up to it.
- Every push to `stable` runs the tests and publishes a [release](https://github.com/kdw623/pikvm-console-ui/releases) named after `VERSION`, with `pikvm-console-ui.tar.gz` attached (just what the installer needs). The install command and `pikvm-console-ui update` download that file, so the downloads badge above counts installs and updates. Bump `VERSION` before pushing to `stable`; the release job refuses to reuse a version.
- `PIKVM_CONSOLE_UI_BRANCH=main pikvm-console-ui update` installs a branch instead of the release, for testing.
- Each page loads its stylesheets and scripts with `?v=<version>-<fingerprint of their content>`, so browsers and CDNs such as Cloudflare always fetch fresh copies after an update.

## Notes for upstream

These came up while building this and would be cheap to fix in kvmd:

1. nginx serves `/share/css/user.css` without the no-cache headers the other locations use, so theme changes get stuck in browser and CDN caches.
2. A pinned or docked tool panel, as in this layout, would let ▲ "hide navbar" become a proper toggle.
3. The recorder saves a GPIO switch as `state` but plays it back from `to`, so a recorded switch doesn't play. Saved macros here work around it.
4. A small API for themes would let the web UI manage `/etc/kvmd/web.css` itself. `kvmd-ui-themes` here is a working example of one, built as a kvmd extra on top of PST.

## License

GPLv3, see [LICENSE](LICENSE). The generated pages include markup from kvmd's `kvm/index.html` and drive kvmd's GPLv3 JavaScript, so this project is GPLv3 as well. PiKVM and kvmd are by Maxim Devaev and the PiKVM contributors. This project isn't affiliated with them.
