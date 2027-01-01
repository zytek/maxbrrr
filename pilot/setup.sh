#!/bin/bash
# From the project root. Install only the trusted bridge in the benchmark guest.
set -euo pipefail
export COPYFILE_DISABLE=1
tar --no-xattrs -cf - src/maxbrrr/{sandbox,_sandbox_workspace}.py pilot/{guest,query}.py |
ssh -F "$HOME/.lima/maxbrrr/ssh.config" -o ControlPath=none -o ForwardAgent=no -l benchmark lima-maxbrrr '
set -eu
umask 077
mkdir -p pilot02
cd pilot02
tar -xf -
test "$(go version)" = "go version go1.26.11 linux/arm64"
GOCACHE="$PWD/warm" CGO_ENABLED=0 GOPROXY=off GOTOOLCHAIN=local go build -p 4 bufio bytes crypto/aes crypto/cipher encoding/hex encoding/json fmt io math os sort strconv strings unicode/utf8 container/heap errors time regexp
du -sh warm
'
