#!/bin/bash
# Optional Debian 13 arm64 guest toolchain. Never run from an evaluation.
set -euo pipefail
umask 077
[[ $(dpkg --print-architecture) == arm64 && $(id -u) != 0 ]]
lock="$(realpath "$(dirname "$0")/browser.lock")"
parent="$HOME/.local/share/spark-eval"
mkdir -p "$parent"
if [[ -f "$parent/browser-v1/.lock" && $(<"$parent/browser-v1/.lock") == "$(sha256sum "$lock" | cut -d' ' -f1)" && -x "$parent/browser-v1/usr/lib/chromium/chromium-headless-shell" ]]; then
    exit 0
fi
if [[ -n ${BROWSER_CACHE:-} ]]; then BROWSER_CACHE=$(realpath "$BROWSER_CACHE"); fi
tmp=$(mktemp -d "$parent/.browser.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/root"
cd "$tmp"
packages=()
while read -r hash file; do
    version=${file#*_}
    version=${version%_*}
    packages+=("${file%%_*}=${version//%3a/:}")
done < "$lock"
if [[ -n ${BROWSER_CACHE:-} ]]; then
    cd "$BROWSER_CACHE"
else
    apt-get download "${packages[@]}"
fi
sha256sum --strict -c "$lock"
while read -r hash file; do dpkg-deb -x "$file" "$tmp/root"; done < "$lock"
echo '<fontconfig><dir>/browser/usr/share/fonts</dir><cachedir>/tmp/fonts</cachedir></fontconfig>' > "$tmp/root/fonts.conf"
sha256sum "$lock" | cut -d' ' -f1 > "$tmp/root/.lock"
mv -T "$tmp/root" "$parent/browser-v1"
