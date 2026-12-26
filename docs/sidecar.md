# Service telemetry for a remote run

Use an operator's normalized service observations to check the engine independently of the Lima guest. The evaluator reads local JSON offline. It never contacts the service or edits the run. Keep raw logs, sampled paths, prompts, headers and request bodies outside the export.

```sh
uv run spark-eval sidecar import RUN_ID .local/operator/events.json
uv run spark-eval sidecar report RUN_ID
```

Import stores a validated file once in `.local/sidecars/RUN_ID.json`. Both commands print a summary with a digest of the normalized export. Exit 0 means no detected issues, 1 means evidence was retained with issues, and 2 means invalid or unavailable evidence, an identity mismatch or a repeated import. Treat absent counters as unknown even when the command succeeds. A summary with issues cannot support a clean comparison.

## Version 1 operator export

This synthetic example illustrates one direct request. Substitute actual run, launch, body and artifact identities and dates.

```json
{
  "version": 1,
  "run": "simulated",
  "launch_id": "pilot01",
  "clock_error_ms": 50,
  "expected_storage": "nfs",
  "expected_manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "samples": [
    {"utc_ms": 9000, "service": "boot01-process01", "memory_mib": 512,
     "storage": "nfs", "manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
    {"utc_ms": 21000, "service": "boot01-process01", "memory_mib": 800,
     "storage": "nfs", "manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
  ],
  "requests": [
    {"job": "repair.1", "ordinal": 1,
     "body_sha256": "abababababababababababababababababababababababababababababababab",
     "thinking_budget": 12288, "reasoning_tokens": 8, "forced_close": false,
     "cached_tokens": 0, "accepted": 3, "drafted": 4}
  ]
}
```

- Use the reviewed launch ID and one stable, opaque process identity per service lifetime. Record increasing UTC epoch milliseconds every 15 seconds or faster. Cover run creation through finalization plus clock uncertainty on both sides. A sample may include `event` set to `guard_stop`, `oom`, `crash` or `restart`. Keep stopped services distinct from failed sandboxes. Peak memory is the maximum reported sample, with coverage shown.
- Before and after the run, check actual storage (`nfs`, `local` or `mixed`) and the digest of the same immutable manifest containing shard, tokenizer, template, embedding and draft hashes. Pin the optional expected values independently before testing to catch a consistent wrong mount or artifact. The operator verifies files and mounts. The importer can detect discrepancies only in submitted evidence.
- Include only requests for the recorded attempts. Exclude warmup, discovery and preflight. Use the attempt key and one-based request order within that attempt. Hash exact HTTP body bytes before parsing or reserialization. Pi joins by SHA-256 of concatenated binary body digests in order, and checks the bridge request count. A direct attempt uses its single body digest. Never match concurrent jobs by approximate timestamp. Supply an empty requests list if correlation is unavailable.
- Use per-request token counts, never cumulative counters. Omit unknown metrics. One missing request invalidates whole-run request totals. One missing counter suppresses its total. Draft acceptance divides summed accepted tokens by summed drafted tokens and stays unknown for a zero denominator. Observed thinking budgets are checked against launch evidence. Never infer a forced close from an answer's length.

The [offline tests](../tests/test_sidecar.py) include a two-request Pi example, launch mismatch, clock uncertainty, changed storage, guard stop and missing evidence.

## Inspect an Infernix journal window

Use this offline diagnostic when the engine reports token counts but omits request body hashes. Capture the same service unit's full journal with `journalctl --user -u UNIT -o cat --no-pager` twice, once immediately before preflight and once after the last Pi response. Keep both snapshots private. Use a single idle launch with one client. Confirm launch identity separately.

```sh
uv run spark-eval sidecar infernix RUN_ID .local/operator/before.log .local/operator/after.log
```

The `infernix-journal-v1` report supports completed single-trial sequential `screen-v1` and `full-v1` Pi runs with thinking enabled. The opening file must be a byte-for-byte prefix of the closing file. Request IDs must be contiguous and all starts and completions must alternate. The diagnostic checks all six recorded probe outcomes in order. It excludes only the calls actually sent, each with a 2,048 output cap and 1,536 thinking budget. A skipped probe requires an explicit `missing_prerequisite` after an invalid response in the same session. It checks each remaining request's mapped effort, output cap and thinking budget against the run. It groups by Pi bridge request count in the exact suite order and requires exact prompt, cache and output token totals for each task. Missing probes, overlapping requests, unmatched counters or unsupported logs give exit 2. A failed task or a finished answer awaiting adjudication can have complete request coverage. The report counts attempts covered and pending grades separately. Pending answers remain unresolved.

- `engine_thinking` counts model thinking separately from Pi's `pi_reasoning` and the engine's injected `control_tokens`. A `budget_hits` event means model thinking reached the per-response budget. Only explicit engine loop markers count toward `loops_concluded` or `loops_stopped`. A controlled response can occur without a loop.
- `controlled_response_s` and `loop_response_s` sum the full engine durations of affected requests. They can overlap and include useful generation time. `first_ttft_s` is the first request's engine time to first token. `median_decode_tps` gives each request equal weight.
- `mixed_acceptance` divides summed accepted tokens by summed proposals across reported speculation strategies. The engine can combine n-grams with another drafter, so this fraction cannot isolate that drafter. Missing observations or a zero denominator yield null.

Exit 0 indicates consistent order and counters only. A different launch with matching counts can look identical. This command prints JSON, leaves run history untouched and creates no service sidecar. Use the request-bound import above for attribution and promotion checks.
