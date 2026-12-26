#!/bin/bash
# Run only on a fresh instance of runner.yaml, via sudo from the Lima login.
set -euo pipefail
umask 022
cd "$(dirname "$0")"
[[ $EUID = 0 && $(hostname) = lima-spark-eval && $(dpkg --print-architecture) = arm64 ]]
[[ $(uname -r) = "$(awk '$1=="kernel" {print $2}' toolchain.lock)" ]]
admin_home=$(getent passwd "${SUDO_USER:?use sudo from the Lima login}" | cut -d: -f6)
test -s "$admin_home/.ssh/authorized_keys"
recipe=$(sha256sum provision.sh runner.yaml toolchain.lock)
stamp=/var/lib/spark-eval/recipe
if [[ -f $stamp && $(cat "$stamp") != "$recipe" ]]; then
    echo "Guest recipe changed. Review the diff and provision a fresh guest." >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mapfile -t packages < <(awk '$1=="deb" {print $2}' toolchain.lock)
missing=()
for spec in "${packages[@]}"; do
    if version=$(dpkg-query -W -f='${Version}' "${spec%=*}" 2>/dev/null); then
        if [[ $version != "${spec#*=}" ]]; then
            echo "Guest package drift: expected $spec, found $version" >&2
            exit 1
        fi
    else
        missing+=("$spec")
    fi
done
if (( ${#missing[@]} )); then
    apt=(apt-get -o APT::Update::Error-Mode=any)
    if [[ -n ${HTTPS_PROXY:-} ]]; then apt+=(-o "Acquire::https::Proxy=$HTTPS_PROXY"); fi
    "${apt[@]}" update
    DEBIAN_FRONTEND=noninteractive "${apt[@]}" install -y --no-install-recommends "${missing[@]}"
fi

# Reject drift on re-provision. Keep downloads out of measured runs.
awk '$2 ~ /^\// {print $1, $2}' toolchain.lock > "$work/installed"
if [[ ! -e $stamp ]] && ! sha256sum --status -c "$work/installed" 2>/dev/null; then
    while read -r hash url; do
        [[ $url == https://* ]] || continue
        file="$work/${url##*/}"
        curl -q --proto '=https' --proto-redir '=https' --retry 3 -fsSL "$url" -o "$file"
        echo "$hash  $file" | sha256sum -c -
        tar --no-same-owner -xf "$file" -C "$work"
    done < toolchain.lock
    install -m755 "$work"/uv-*/uv /usr/bin/uv
    install -m755 "$work"/node-*/bin/node /usr/bin/node
    mv -T "$work/go" /usr/lib/go
    ln -s /usr/lib/go/bin/go /usr/bin/go
    ln -s /usr/lib/go/bin/gofmt /usr/bin/gofmt
    mv -T "$work/pi" /usr/lib/pi-coding-agent
    cat >/usr/bin/pi <<'PI'
#!/bin/sh
export PI_SKIP_VERSION_CHECK=1
exec /usr/lib/pi-coding-agent/pi "$@"
PI
    chmod 755 /usr/bin/pi
fi
sha256sum -c "$work/installed"

if ! id benchmark >/dev/null 2>&1; then
    useradd --create-home --shell /bin/bash benchmark
fi
[[ $(id -Gn benchmark) = benchmark ]]
# Write as benchmark, never as root into a user-controlled directory.
sudo -Hu benchmark bash -ec '
    cd
    umask 077
    mkdir -p .ssh
    cat >.ssh/authorized_keys
' < "$admin_home/.ssh/authorized_keys"
loginctl enable-linger benchmark
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
install -d /var/lib/spark-eval
printf '%s\n' "$recipe" > "$stamp"
cat "$stamp"
