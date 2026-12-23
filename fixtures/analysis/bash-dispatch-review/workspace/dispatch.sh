#!/usr/bin/env bash
set -u

dispatch() {
    local pool=$1
    shift
    local -a argv=(--pool "$pool")
    local job
    for job in "$@"; do
        [[ -n $job ]] || continue
        argv+=(--job "$job")
    done
    render ${argv[@]}
}

render() {
    local IFS='|'
    printf '%s\n' "$*"
}

printf 'night='; dispatch west "build docs" test
printf 'day='; dispatch east "" "unit" "unit"
printf 'dusk='; dispatch "zone 1" "sync"
printf 'dawn='; dispatch west
