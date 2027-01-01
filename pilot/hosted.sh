#!/bin/bash
# Explicitly billable. Requires the checked-in route to match the public catalog.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
case "${1:-}" in recover|recovery-study|smoke|screen|core|low|lowrest|lowall|challenge|challenge-low|challenge5|challenge5-low) ;; *) exit 2 ;; esac
mkdir -p .local/v2
uv run --offline --frozen brrr --root ../maxbrrr-results inspect -p openrouter-qwen4-bf16 |
python3 -c 'import json,sys
d=json.load(sys.stdin)["observed"]
if (d["catalog_model"],d["catalog_tag"],d["catalog_provider"],d["catalog_quantization"])!=("qwen/qwen4-35b-a3b-20261203","featherless/bf16","Featherless","bf16") or not {"high","low"}.issubset(d["catalog_efforts"].split(",")):sys.exit(1)' "$1"
bash pilot/run.sh "$@"
