#!/bin/bash
# Explicitly billable. Requires the checked-in route to match the public catalog.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
case "${1:-}" in retry-missing|retry-429|nano-zdr|coreweave-low|nano-default|simple|campaign|standard|standard-low|standard5|standard5-low|screen-low|recover|recovery-study|smoke|screen|core|low|lowrest|lowall|challenge|challenge-low|challenge5|challenge5-low) ;; *) exit 2 ;; esac
mkdir -p .local/v2
exec bash pilot/run.sh "$@"
