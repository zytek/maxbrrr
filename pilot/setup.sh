#!/bin/bash
# Stage only reviewed source and trusted tests. Never transfer private histories.
set -euo pipefail
umask 077
export COPYFILE_DISABLE=1
cd "$(dirname "$0")"
files=(go.mod cmd/{buildgrade,laned,sqlgrade}/*.go)
for file in "${files[@]}"; do test -f "$file" && test ! -L "$file" || exit 1; done
tar --no-xattrs -cf - "${files[@]}" |
ssh -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -F "$HOME/.lima/maxbrrr/ssh.config" -o ControlPath=none -o ForwardAgent=no -o BatchMode=yes -l benchmark lima-maxbrrr '
set -eu
umask 077
stage=$(mktemp -d "$HOME/worker04.XXXXXXXX")
trap "rm -rf -- \"$stage\"" EXIT
cd "$stage"
tar -xf -
export GOTOOLCHAIN=local GOPROXY=off GOWORK=off
test "$(go version)" = "go version go1.26.11 linux/arm64"
if [ -x "$HOME/.cache/mb-cc/cc" ]; then export CC="$HOME/.cache/mb-cc/cc"; fi
CGO_ENABLED=0 go build -trimpath -o buildgrade ./cmd/buildgrade
export CGO_ENABLED=1
go build -trimpath -o laned ./cmd/laned
go build -trimpath -o sqlgrade ./cmd/sqlgrade
go test -c -trimpath -tags sqlgrade_sandbox -o sqltest ./cmd/sqlgrade
go test ./cmd/laned ./cmd/buildgrade
go vet ./cmd/...
GOCACHE="$PWD/warm" CGO_ENABLED=0 go build -p 4 bufio bytes crypto/aes crypto/cipher encoding/hex encoding/json fmt io math os sort strconv strings unicode/utf8 container/heap errors time regexp
find cmd go.mod -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > worker.sha256
find warm laned sqltest buildgrade sqlgrade -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > warm.sha256
./laned inspect
cd "$HOME"
dest="pilot04-$(sha256sum "$stage/worker.sha256" | cut -d" " -f1)"
if test -e "$dest"; then
    cd "$dest"
    cmp "$stage/worker.sha256" worker.sha256
    sha256sum --quiet -c worker.sha256
    sha256sum --quiet -c warm.sha256
    for name in laned sqltest buildgrade sqlgrade;do cmp "$stage/$name" "$name";done
else
    mv -T "$stage" "$dest"
fi
sha256sum "$HOME/$dest/warm.sha256" | cut -d" " -f1
echo "$dest"
'
