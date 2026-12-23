#!/usr/bin/env bash
# Filter a backup manifest down to files that can be copied.
status=0
while read -d '' path; do
    for file in $path; do
        if [[ -f $file ]]; then
            printf '%s\0' "$file"
        else
            status=1
        fi
    done
done
exit "$status"
