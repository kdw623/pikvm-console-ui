# Community themes

Themes for PiKVM Console UI, made by its users. Everything in here is a plain `.css` file. To use one, open **Settings → Interface** on your PiKVM or [hub](https://github.com/kdw623/pikvm-console-hub), open the **Color theme** or **Layout theme** list, and pick it. It applies to every browser that opens that PiKVM or hub. (Before version 0.10.0: download the file, then use **Upload theme**.)

This folder is the only place where these themes live. Every PiKVM and hub lists them straight from the `main` branch, so a theme that's added or updated here shows up everywhere within minutes, without a release.

**Pictures of every theme:** [color themes](colors/README.md) · [layout themes](layouts/README.md)

There are two kinds, and you can mix them: one color theme plus one layout theme at a time.

| Folder | What a theme can change | Safe to use from a stranger? |
|---|---|---|
| [`colors/`](colors/) | Colors only. One `:root { }` block of the UI's color variables. | Yes: every value must be a color, so it can't do anything else. |
| [`layouts/`](layouts/) | Any CSS: sizes, spacing, fonts, hiding things. | Mostly: it can't load anything from the network or leak what you type, but it can make the page look broken. Switch back to the **Standard** layout to undo it. |

## The header

Every theme starts with a comment like this:

```css
/*
 * @name Ember
 * @author Kristopher Warnock
 * @version 1.0
 * @description Warm charcoal with an orange accent.
 * @type colors
 * @base blue
 */
```

- `@name` (required, 40 characters max) also sets the theme's id, so `Night Owl` becomes `night-owl`. Uploading a theme with a name you already have offers to replace it.
- `@author` and `@version` are required for themes in this folder.
- `@description`: one sentence, 200 characters max.
- `@type`: `colors` (the default) or `layout`.
- `@layout` (color themes only, optional): the layout theme that yours goes with, such as `Win 95`. **Surprise me** then always shows them together. You don't need it if they have the same name: those are a pair already.
- `@base` (color themes only): `blue` or `carbon`, the built-in theme yours starts from. Pick `carbon` if your accent is light and needs dark text on it, and set `--accent-fg` too.

## Color themes

After the header, a color theme is exactly one `:root { }` block of color variables. Leave a variable out and it comes from the base theme.

```css
:root {
	--bg: #0f0c0a;
	--surface: #1e1814;
	--accent: #e8742c;
	--text: #efe7e1;
}
```

Variables: `--bg`, `--topbar`, `--panel`, `--surface`, `--surface-2`, `--surface-3`, `--border`, `--border-strong`, `--text`, `--text-dim`, `--text-faint`, `--accent`, `--accent-hover`, `--accent-fg`, `--accent-text`, `--accent-soft`, `--accent-border`, `--label`, `--danger`, `--danger-soft`, `--ok`, `--warn`, `--kbd-bg`, `--kbd-border`, `--track`.

Values: `#hex`, `rgb()`, `rgba()`, `hsl()` or `hsla()`, made only of numbers. Anything else is rejected.

The UI is designed for dark themes, but light ones work too: on a light `--topbar`, `--bg` or `--panel`, the logo and the hover text turn dark by themselves. See [`colors/retro-mac-7-5.css`](colors/retro-mac-7-5.css).

## Layout themes

After the header (`@type layout`), anything goes, except these, which are blocked so a layout theme can't load things from the network or leak what you type:

`url()`, `@import`, `image-set()`, `src()`, `expression()`, `javascript:`, backslash escapes (`\`), and `<`.

Other limits: 64 KB, braces must match, and comments must be closed.

Tips:

- The page is the same on desktop and phone, but phones (720px wide and under) get their own layout rules. Wrap your rules in `@media (min-width: 721px) { }` or `@media (max-width: 720px) { }` to target one, like [`layouts/compact-layout.css`](layouts/compact-layout.css) does.
- To find element ids and classes, open your browser's developer tools (F12) and inspect the page.
- The same layout theme styles the console, the home and sign-in pages, and the hub's pages (`.machine`, `.hub-dialog`, `.hub-menu`).
- Layout themes load after the UI's own CSS, so a rule with the same selector wins. Use `!important` only if you have to.

## Making one

1. On your PiKVM, open **Settings → Interface** and tap **Color template** or **Layout template**. The color template contains every color currently on screen.
2. Edit it, then upload it with **Upload theme**. It applies right away, so you can tweak and re-upload (choose Replace).
3. For a layout theme, check it on a phone too, or confine it to bigger screens with a media query.

## Adding yours to this folder

1. Fork the repo and put your file in `colors/` or `layouts/`, named after the theme. `@name Night Owl` is `colors/night-owl.css` if it's a color theme and `layouts/night-owl-layout.css` if it's a layout, so nobody ends up with two files of the same name. Words in front are fine: "Win 95" is in `retro-win-95.css`.
2. Run the checker. It applies the same rules as the PiKVM, plus the folder rules above, and adds your theme to `index.json`, the list that PiKVMs and hubs show, and to the pages with the pictures:
   ```sh
   python3 tests/check_themes.py
   ```
3. Take its picture with `python3 tests/theme_pictures.py <kvmd web>` (see [Building and testing](../README.md#building-and-testing)), then run the checker once more. Can't get that to work? Skip it and put a screenshot in the pull request.
4. Open a pull request with everything that changed. For a layout theme, add a screenshot from a phone.

Changing a theme that's already here? Raise its `@version`, or nobody who has it is offered the update. Renaming one? Change its `@name` and its file name together, and run the checker again: PiKVMs and hubs find the files through `index.json`.

Themes are `.css` files only: no images, fonts, scripts or other formats. (The pictures are in [`docs/screenshots/themes/`](../docs/screenshots/themes/), and nothing loads them but these pages.) Pull requests run the same check automatically.
