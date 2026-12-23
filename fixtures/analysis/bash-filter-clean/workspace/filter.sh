#!/usr/bin/env bash
set -u

children() {
    local root=$1
    shift
    local -a found=()
    local path rest
    for path in "$@"; do
        [[ $path == "$root/"* ]] || continue
        rest=${path#"$root/"}
        [[ -n $rest && $rest != */* ]] || continue
        found+=("$rest")
    done
    local IFS='|'
    printf '%s\n' "${found[*]}"
}

printf 'tree='; children src src/lib src/lib/file src/ src src2/main src/.data
printf 'space='; children "my files" "my files/a b" "my files/ file "
printf 'star='; children 'p*' 'pkg/a' 'p*/b' 'p*/?' 'p*/b'
printf 'empty='; children logs
