#!/bin/bash
# PiKVM Console UI - installer
# Author: Kristopher Warnock
#
# Adds the new interface at /ui/ next to the stock one. Nothing stock is changed:
# the classic UI stays at /kvm/ and the stock home page at /.
# Also installs the theme service (kvmd-ui-themes), which stores uploaded themes and the
# "Open this interface by default" switch on PiKVM's persistent storage partition, and
# plugs into kvmd-nginx as a kvmd "extra".
# It also adds the `pikvm-console-ui` command, so later on you just run:
#   pikvm-console-ui update      get the latest stable version from GitHub and install it
#   pikvm-console-ui version     installed vs. latest
#   pikvm-console-ui uninstall   remove it (uploaded themes are kept on the storage partition)
#
#   ./install.sh            install or update from this folder
#   ./install.sh uninstall  remove it
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
WEB="${KVMD_WEB:-/usr/share/kvmd/web}"
EXTRA="${KVMD_EXTRAS:-/usr/share/kvmd/extras}/ui-themes"
LIB="${UI_LIB:-/usr/local/lib/pikvm-console-ui}"
BIN="${UI_BIN:-/usr/local/bin}"
UNIT="${UI_UNIT_DIR:-/etc/systemd/system}/kvmd-ui-themes.service"
NGINX_DIR="${KVMD_NGINX_DIR:-/etc/kvmd/nginx}"
DEFAULT_DATA="/var/lib/kvmd/pst/data/ui-themes"
BUILT_FOR="4.246"
VERSION="$(cat "$HERE/VERSION" 2>/dev/null || echo "?")"

die() { echo "install.sh: $*" >&2; exit 1; }
note() { echo "  $*"; }
[ "$(id -u)" -eq 0 ] || die "run as root (su -)"
[ -d "$WEB/kvm" ] && [ -d "$WEB/share" ] || die "kvmd web files not found at $WEB"

check_package() {
	[ -d "$HERE/web/ui" ] && [ -d "$HERE/web/share/ui/login" ] || die "package is incomplete (missing web/)"
	[ -f "$HERE/share/ui/console.js" ] || die "package is incomplete (missing share/ui/)"
	[ -f "$HERE/server/kvmd-ui-themes.py" ] || die "package is incomplete (missing server/)"
	[ -f "$HERE/bin/pikvm-console-ui" ] || die "package is incomplete (missing bin/)"
}

remount_rw() {
	if command -v rw >/dev/null 2>&1; then
		rw >/dev/null 2>&1
		trap 'ro >/dev/null 2>&1 || true' EXIT
	fi
}

# Test the full kvmd-nginx config (with every extra) before touching the running server.
nginx_config_ok() {
	command -v kvmd-nginx-mkconf >/dev/null 2>&1 && command -v nginx >/dev/null 2>&1 || return 0
	local tmp
	tmp="$(mktemp /tmp/kvmd-nginx-test.XXXXXX)"
	if kvmd-nginx-mkconf "$NGINX_DIR/nginx.conf.mako" "$tmp" >/dev/null 2>&1 \
		&& nginx -t -q -p "$NGINX_DIR" -c "$tmp" -g "pid /tmp/kvmd-nginx-test.pid; user kvmd-nginx; error_log stderr;" 2>/tmp/kvmd-nginx-test.log; then
		rm -f "$tmp"
		return 0
	fi
	rm -f "$tmp"
	return 1
}

reload_nginx() {
	command -v systemctl >/dev/null 2>&1 || return 0
	systemctl reload kvmd-nginx 2>/dev/null || systemctl restart kvmd-nginx
}

# Create the theme folder on the persistent storage partition (PST) and print its path.
setup_storage() {
	command -v kvmd-pstrun >/dev/null 2>&1 || return 1
	local out
	out="$(timeout 60 kvmd-pstrun -- sh -c 'mkdir -p "$KVMD_PST_DATA/ui-themes/themes" "$KVMD_PST_DATA/ui-themes/layouts" && chown -R kvmd:kvmd "$KVMD_PST_DATA/ui-themes" && echo "PST_DATA=$KVMD_PST_DATA"' 2>/dev/null)" || return 1
	out="$(echo "$out" | sed -n 's/^PST_DATA=//p' | tail -n 1)"
	[ -n "$out" ] || return 1
	echo "$out/ui-themes"
}

install_theme_service() {
	local data="$1"
	install -D -m 0755 "$HERE/server/kvmd-ui-themes.py" "$LIB/kvmd-ui-themes.py"
	sed -e "s|@DATA_DIR@|$data|" -e "s|@LIB@|$LIB|" "$HERE/server/kvmd-ui-themes.service" > "$UNIT"
	chmod 0644 "$UNIT"
	mkdir -p "$EXTRA"
	install -m 0644 "$HERE/server/extras/ui-themes/manifest.yaml" \
		"$HERE/server/extras/ui-themes/nginx.ctx-http.conf" \
		"$HERE/server/extras/ui-themes/nginx.ctx-server.conf" "$EXTRA/"
	if command -v systemctl >/dev/null 2>&1; then
		systemctl daemon-reload
		systemctl enable kvmd-ui-themes >/dev/null 2>&1
		systemctl restart kvmd-ui-themes
	fi
}

remove_theme_service() {
	if command -v systemctl >/dev/null 2>&1; then
		systemctl disable --now kvmd-ui-themes >/dev/null 2>&1 || true
	fi
	rm -rf "$EXTRA"
	rm -f "$LIB/kvmd-ui-themes.py" "$UNIT" "${UI_FLAG_FILE:-/run/kvmd/ui-open-new}"
	if command -v systemctl >/dev/null 2>&1; then
		systemctl daemon-reload
	fi
}

case "${1:-install}" in
	install)
		check_package
		kvmd_ver="$(pacman -Q kvmd 2>/dev/null | awk '{print $2}' | cut -d- -f1 || true)"
		if [ -n "$kvmd_ver" ] && [ "$kvmd_ver" != "$BUILT_FOR" ]; then
			echo "note: built for kvmd $BUILT_FOR, this PiKVM runs $kvmd_ver."
			echo "      It will probably work; if not, the classic UI at /kvm/ is untouched."
		fi
		remount_rw

		# 1. Web pages
		# web/ holds the pages build.py generated; share/ui/ the stylesheets and scripts as written
		rm -rf "$WEB/ui" "$WEB/share/ui"
		cp -r "$HERE/web/ui" "$WEB/ui"
		mkdir -p "$WEB/share/ui"
		cp "$HERE"/share/ui/*.css "$HERE"/share/ui/*.js "$WEB/share/ui/"
		cp -r "$HERE/web/share/ui/login" "$WEB/share/ui/login"
		chmod -R a+rX "$WEB/ui" "$WEB/share/ui"
		echo "PiKVM Console UI $VERSION installed."

		# 2. Theme service
		storage_ok=1
		data="$(setup_storage)" || { storage_ok=0; data="$DEFAULT_DATA"; }
		install_theme_service "$data"
		if nginx_config_ok; then
			reload_nginx
			if [ "$storage_ok" -eq 1 ]; then
				echo "Theme service installed. Uploaded themes are saved in $data"
			else
				echo "Theme service installed, but PiKVM's persistent storage isn't available,"
				note "so uploads are off (the built-in themes still work). Check: systemctl status kvmd-pst"
			fi
		else
			echo "warning: the web server rejected the theme service's config, so it was NOT enabled."
			note "Your PiKVM web interface is unchanged and still works. Details:"
			sed 's/^/    /' /tmp/kvmd-nginx-test.log 2>/dev/null | head -n 5 || true
			remove_theme_service
		fi

		# 3. The update command, plus what it needs to uninstall later
		install -D -m 0755 "$HERE/bin/pikvm-console-ui" "$BIN/pikvm-console-ui"
		install -D -m 0644 "$HERE/install.sh" "$LIB/install.sh"
		install -D -m 0644 "$HERE/VERSION" "$LIB/VERSION"

		echo "Open https://<your-pikvm>/ui/   (classic interface: /kvm/)"
		echo "To update later, run: pikvm-console-ui update"
		;;
	uninstall)
		remount_rw
		remove_theme_service
		reload_nginx
		rm -rf "$WEB/ui" "$WEB/share/ui" "$LIB"
		rm -f "$BIN/pikvm-console-ui"
		echo "PiKVM Console UI removed. The stock interface was never touched."
		note "Your PiKVM's address and sign-in page are back to the classic interface."
		note "Uploaded themes, saved macros and settings are still on the storage partition. To delete them too:"
		note "kvmd-pstrun -- rm -rf $DEFAULT_DATA"
		;;
	*)
		echo "usage: install.sh [install|uninstall]"
		exit 1
		;;
esac
