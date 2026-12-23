#!/usr/bin/env bash
set -u

summarize() {
    local count=0 units=0 state amount
    printf '%s\n' "$@" | while IFS=: read -r state amount; do
        [[ $state == ready ]] || continue
        count=$((count + 1))
        units=$((units + amount))
    done
    printf '%d/%d\n' "$count" "$units"
}

printf 'queue='; summarize held:10 ready:3 ready:5 held:7
printf 'pause='; summarize held:0 held:2
printf 'drain='; summarize done:4
