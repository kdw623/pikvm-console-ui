# PiKVM Console UI

A redesigned web interface for [PiKVM](https://pikvm.org), with a cleaner console, a real phone layout, a terminal tab and uploadable themes. It installs **next to** the stock interface and changes nothing stock, so the classic UI is always one click away and one command removes it.

> **Unofficial.** This is a community project by Kristopher Warnock. It's not made or supported by the PiKVM team, so please don't send them bug reports about it. Open an issue here instead.

![Console, Blue theme](docs/screenshots/console-blue.png)

| Carbon theme | Ember theme (uploaded) |
|---|---|
| ![Carbon](docs/screenshots/console-carbon.png) | ![Ember](docs/screenshots/console-ember.png) |

| Phone, with the compact keyboard | Theme menu |
|---|---|
| <img src="docs/screenshots/phone-keyboard.png" width="300"> | ![Theme menu](docs/screenshots/theme-menu.png) |

More: [device home](docs/screenshots/home.png) · [sign in](docs/screenshots/sign-in.png) · [terminal tab](docs/screenshots/terminal-tab.png)

## Features

- **Console:** a top bar with host status, resolution, fps and stream mode, plus screenshot, full screen, Terminal, Power, Settings and Account.
- **Tool panel** (collapsible): Keys (shortcuts, SysRq, on-screen keyboard), Text (send text to the host, read the screen with OCR), Macros and Drive.
- **Terminal tab:** switch between Console and Terminal without losing the shell session. A live preview of the remote computer sits beside the terminal.
- **Phones:** the video stays pinned at the top. A keyboard dock lets you type with the phone's own keyboard straight into the host, and a compact full keyboard sized for a phone is one tap away. There's also a mouse dock with big Left / Mid / Right buttons.
- **Themes:** Blue and Carbon are built in. Upload your own `.json` themes from Settings → Interface, and the pick applies to every browser that opens the PiKVM. See [Themes](#themes).
- **Open by default (optional):** one switch makes your PiKVM's address open this interface instead of the classic one.
- **Host power:** confirmations appear in the panel, and they work with touch.

## Compatibility

- Built and tested against **kvmd 4.246** on a **PiKVM v3**. Other kvmd versions will probably work. The installer warns about a version mismatch, and the page shows a notice after a kvmd update.
- Uploading themes needs PiKVM's persistent storage partition (PST, standard on current PiKVM OS images). Without it, everything else still works.
- Nothing stock is modified. The classic interface stays at `/kvm/`.

## Install

On the PiKVM, as root (SSH in, or use the web terminal and run `su -`):

```sh
cd /tmp
curl -L https://github.com/kdw623/pikvm-console-ui/archive/refs/tags/v0.4.2.tar.gz | tar xz
pikvm-console-ui-0.4.2/install.sh
```

Then open `https://<your-pikvm>/ui/`.

To update, run the same commands with the newer version number from [Releases / Tags](https://github.com/kdw623/pikvm-console-ui/tags). Your uploaded themes and settings are kept.

## Uninstall

```sh
/tmp/pikvm-console-ui-0.4.2/install.sh uninstall
```

If `/tmp` was cleared (it is on every reboot), download the same version again first. Uninstalling removes the pages, the theme service and its web server hook. Uploaded themes stay on the storage partition, and the uninstaller prints the command to delete them.

## Open the new interface by default

Settings → Interface → **Open this interface by default**. While it's on, your PiKVM's address (`/`) and the stock sign-in page redirect to `/ui/` and the new sign-in page, for every browser. Turn it off and they behave exactly as stock again.

- The classic console at `/kvm/` is never redirected.
- Adding `?classic=1` skips the redirect once: `/?classic=1` for the stock home page, `/login/?classic=1` for the stock sign-in page.
- To turn it off without the UI, run `rm /run/kvmd/ui-open-new` over SSH. That lasts until the next reboot. The switch or `install.sh uninstall` turns it off for good.

## Themes

A theme is a small JSON file of colors layered on one of the built-in themes. Anything left out comes from the base. The easiest start is **Get template** in Settings → Interface, which downloads every color currently on screen. Two examples are in [`themes/`](themes/) (Ember and Moss), and pull requests with new themes are welcome.

```json
{
	"format": "pikvm-console-ui-theme/1",
	"name": "Ember",
	"author": "Kristopher Warnock",
	"version": "1.0",
	"description": "Warm charcoal with an orange accent.",
	"base": "blue",
	"colors": { "bg": "#0f0c0a", "surface": "#1e1814", "accent": "#e8742c", "text": "#efe7e1" }
}
```

- `base`: `blue` or `carbon`. Pick `carbon` if your accent is light and needs dark text on it (set `accent-fg` too).
- `colors`: any of `bg`, `topbar`, `panel`, `surface`, `surface-2`, `surface-3`, `border`, `border-strong`, `text`, `text-dim`, `text-faint`, `accent`, `accent-hover`, `accent-fg`, `accent-text`, `accent-soft`, `accent-border`, `label`, `danger`, `danger-soft`, `ok`, `warn`, `kbd-bg`, `kbd-border`, `track`.
- Values must be `#hex`, `rgb()`, `rgba()`, `hsl()` or `hsla()` made only of numbers. Anything else is rejected, so a theme can only change colors.
- The name sets the theme's id, so uploading a theme with the same name offers to replace it.
- Files must be under 4 KB (kvmd-nginx's request limit). A complete theme is about 2 KB.
- The UI is designed for dark themes. A light theme is allowed, but a few hover states are fixed white.

## How it works

kvmd's own JavaScript does all the device work: the stream, keyboard and mouse, power, virtual drive, macros and OCR. Those modules find their controls by element id. This UI is a set of new pages that put those same ids into a new layout, and a small glue script (`share/ui/console.js`) handles only the new chrome. `build.py` checks that every id the stock code looks up exists exactly once.

The theme service, `server/kvmd-ui-themes.py`, is a small Python service with no extra packages. It runs as the `kvmd` user on `/run/kvmd/ui-themes.sock` and plugs into kvmd-nginx as a kvmd "extra":

- kvmd-nginx proxies `/ui-themes/` to it after checking the PiKVM login. Only `GET /ui-themes/active` (colors only) is public, for the sign-in page.
- Themes and settings are written through `kvmd-pstrun`, which makes the storage partition writable for just that one command. The root filesystem stays read-only.
- Requests that change anything need an `X-UI-Themes: 1` header, which cross-site forms can't send.
- The "open by default" switch is mirrored into `/run/kvmd/ui-open-new`. The extra's `location = /` and `location = /login/` redirect while that file exists, and otherwise do exactly what kvmd's own locations do.
- Before reloading the web server, the installer tests the complete kvmd-nginx config. If the test fails, it backs the theme service out and leaves the web interface as it was.

What goes where:

| What | Where |
|---|---|
| Web pages | `/usr/share/kvmd/web/ui`, `/usr/share/kvmd/web/share/ui` |
| Theme service | `/usr/local/lib/pikvm-console-ui/kvmd-ui-themes.py`, unit `kvmd-ui-themes.service` |
| Web server hook | `/usr/share/kvmd/extras/ui-themes/` |
| Uploaded themes and settings | `/var/lib/kvmd/pst/data/ui-themes/` (persistent storage partition) |
| "Open by default" flag | `/run/kvmd/ui-open-new` |

The package manager doesn't own any of these, so `pikvm-update` leaves them alone. If they ever disappear, run the installer again.

## Repository layout

| Path | What |
|---|---|
| `src/` | Page templates (`console.html`, `home.html`, `login.html`) and the icon sprite |
| `share/ui/` | Stylesheets and scripts, installed as they are |
| `web/` | Pages generated by `build.py` from `src/`, committed so the repo installs without building |
| `server/` | The theme service, its systemd unit and the kvmd-nginx extra |
| `themes/` | Example themes |
| `tests/` | Tests for the theme service |
| `install.sh` | Installer and uninstaller |

## Building and testing

The templates pull stock elements (the stream window, keyboards, the about dialog) out of kvmd's `kvm/index.html`, so building needs a copy of kvmd's web folder. The PiKVM's own `/usr/share/kvmd/web` works:

```sh
python3 build.py /usr/share/kvmd/web web/
```

In `src/console.html`, `{{stock id}}` pulls a stock element from `kvm/index.html` verbatim, `{{ic name}}` inserts an icon, and `{{tg id}}` inserts a toggle switch.

Theme service tests (any machine with Python 3, no PiKVM needed):

```sh
python3 tests/test_themes_service.py
```

## Notes for upstream

These came up while building this and would be cheap to fix in kvmd:

1. nginx serves `/share/css/user.css` without the no-cache headers the other locations use, so theme changes get stuck in browser and CDN caches.
2. A pinned or docked tool panel, as in this layout, would let ▲ "hide navbar" become a proper toggle.
3. A small API for themes would let the web UI manage `/etc/kvmd/web.css` itself. `kvmd-ui-themes` here is a working example of one, built as a kvmd extra on top of PST.

## License

GPLv3, see [LICENSE](LICENSE). The generated pages include markup from kvmd's `kvm/index.html` and drive kvmd's GPLv3 JavaScript, so this project is GPLv3 as well. PiKVM and kvmd are by Maxim Devaev and the PiKVM contributors. This project isn't affiliated with them.
