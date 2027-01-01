#!/bin/bash
# Checked-in worker only. Fail if the guest files differ from this controller.
set -euo pipefail
umask 077
export COPYFILE_DISABLE=1
cd "$(dirname "$0")/.."
files=(src/maxbrrr/{sandbox,_sandbox_workspace}.py pilot/{affinity,build,check_lanes,guest,query,profile}.py)
for file in "${files[@]}"; do test -f "$file" && test ! -L "$file" || exit 1; done
tar --no-xattrs -cf - "${files[@]}" |
ssh -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -F "$HOME/.lima/maxbrrr/ssh.config" -o ControlPath=none -o ForwardAgent=no -o BatchMode=yes -l benchmark lima-maxbrrr '
set -eu
umask 077
stage=$(mktemp -d "$HOME/worker03.XXXXXXXX")
trap "rm -rf -- \"$stage\"" EXIT
cd "$stage"
tar -xf -
test "$(go version)" = "go version go1.26.11 linux/arm64"
python3 -IBS -c "import sqlite3,sys;sys.exit(sqlite3.sqlite_version != \"3.46.1\")"
python3 -IBS pilot/check_lanes.py
GOCACHE="$PWD/warm" CGO_ENABLED=0 GOPROXY=off GOTOOLCHAIN=local go build -p 4 bufio bytes crypto/aes crypto/cipher encoding/hex encoding/json fmt io math os sort strconv strings unicode/utf8 container/heap errors time regexp
find src pilot -type f -name "*.py" -print0 | sort -z | xargs -0 sha256sum > worker.sha256
find warm -type f -print0 | sort -z | xargs -0 sha256sum > warm.sha256
cd "$HOME"
dest="pilot03-$(sha256sum "$stage/worker.sha256" | cut -d" " -f1)"
if test -e "$dest"; then
    cd "$dest"
    cmp "$stage/worker.sha256" worker.sha256
    sha256sum --quiet -c worker.sha256
    sha256sum --quiet -c warm.sha256
else
    mv -T "$stage" "$dest"
fi
sha256sum "$HOME/$dest/warm.sha256" | cut -d" " -f1
echo "$dest"
'
