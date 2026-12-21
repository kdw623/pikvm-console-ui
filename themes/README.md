# Community themes

Themes for PiKVM Console UI, made by its users. Everything in here is a plain `.css` file. To use one, download it and upload it on your PiKVM in **Settings → Interface → Upload theme**. It applies to every browser that opens that PiKVM.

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

The UI is designed for dark themes. Light themes are allowed, but a few hover states are fixed white.

## Layout themes

After the header (`@type layout`), anything goes, except these, which are blocked so a layout theme can't load things from the network or leak what you type:

`url()`, `@import`, `image-set()`, `src()`, `expression()`, `javascript:`, backslash escapes (`\`), and `<`.

Other limits: 64 KB, braces must match, and comments must be closed.

Tips:

- The page is the same on desktop and phone, but phones (720px wide and under) get their own layout rules. Wrap your rules in `@media (min-width: 721px) { }` or `@media (max-width: 720px) { }` to target one, like [`layouts/compact.css`](layouts/compact.css) does.
- To find element ids and classes, open your browser's developer tools (F12) and inspect the page.
- Layout themes load after the UI's own CSS, so a rule with the same selector wins. Use `!important` only if you have to.

## Making one

1. On your PiKVM, open **Settings → Interface** and tap **Color template** or **Layout template**. The color template contains every color currently on screen.
2. Edit it, then upload it with **Upload theme**. It applies right away, so you can tweak and re-upload (choose Replace).
3. For a layout theme, check it on a phone too, or confine it to bigger screens with a media query.

## Adding yours to this folder

1. Fork the repo and put your file in `colors/` or `layouts/`, named after the theme: `@name Night Owl` → `night-owl.css`.
2. Run the checker. It applies the same rules as the PiKVM, plus the folder rules above:
   ```sh
   python3 tests/check_themes.py
   ```
3. Open a pull request with a screenshot of your theme on desktop (and on a phone for layout themes).

Only `.css` files are accepted in this folder: no images, fonts, scripts or other formats. Pull requests run the same check automatically.
