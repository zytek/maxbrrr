#!/bin/bash
# Private per-run SSH master keeps eight simultaneous graders off sshd's authentication path.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
tmp=$(mktemp -d /tmp/maxbrrr.XXXXXXXX)
export PILOT_SOCKET="$tmp/socket"
opts=(-o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -F "$HOME/.lima/maxbrrr/ssh.config" -S "$PILOT_SOCKET" -o ForwardAgent=no -o BatchMode=yes -l benchmark)
cleanup() {
  ssh "${opts[@]}" -O exit lima-maxbrrr >/dev/null 2>&1 || true
  rm -rf -- "$tmp"
}
trap cleanup EXIT
go build -o "$tmp/pilot" .
ssh "${opts[@]}" -o ControlPersist=15m -MNf lima-maxbrrr
"$tmp/pilot" "$@"
