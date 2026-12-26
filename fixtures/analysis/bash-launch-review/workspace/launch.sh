#!/usr/bin/env bash
set -u

launch() {
    local tag=$1
    shift
    local -a args=(run)
    if [[ -n $tag ]]; then
        args+=(--tag "${tag// /}")
    fi
    if (( $# )); then
        args+=(-- "$*")
    fi
    local IFS='|'
    printf '%s\n' "${args[*]}"
}

printf 'empty='; launch '' 'night shift'
printf 'idle='; launch ''
printf 'mirror='; launch prod echo echo
printf 'label='; launch 'a b' report
printf 'pair='; launch '' 'one job' '-x'
