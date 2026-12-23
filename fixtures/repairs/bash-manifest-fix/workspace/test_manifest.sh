#!/usr/bin/env bash
set -eu

result=$(mktemp)
trap 'rm -f -- "$result"' EXIT
printf 'manifest.sh\0test_manifest.sh\0' | bash manifest.sh > "$result"
cmp "$result" <(printf 'manifest.sh\0test_manifest.sh\0')
if printf 'missing.txt\0' | bash manifest.sh > "$result"; then
    exit 1
else
    [[ $? -eq 1 && ! -s $result ]]
fi
echo passed
