# Qualify spark.cu Crown on one DGX Spark

Decide whether Mistral 5 Nano Preview on Crown improves strict Pi repository
success and validated tasks per wall hour over a deliberately chosen Spark
reference. Keep Qwen4 and Flash Next comparisons separate. Choose eligible
run IDs before examining Crown scores. Match evaluator, fixtures, guest,
suite, width, seed and limits. Report different tokenizers, model families
and native reasoning policies as deployment differences.

## Operator handoff

The Spark checkout is `~/git/local/spark.cu` at v12.0.1. The local
`serve-crown.sh --check` checks the NAS files and prints arguments without
opening a port. Use the existing GB10 CUDA environment. No server management
belongs in the evaluator. Coordinate exclusive GPU access before launching
`./serve-crown.sh` on Spark. Do not overlap an existing service. Wait for
model loading and warmup to finish. Record cold NAS load time separately.
The loader discards file-cache pages once the tensors are copied. Verify
resident model memory and check NFS read counters before and after a warm
probe. Avoid a second full copy in the file cache on unified memory.

Forward Spark loopback port 9003 to Mac loopback through SSH. In the
private Lima target registry use the guest's literal host gateway address
and the same port. Check the model alias through the tunnel from Lima.
Keep the API private. Follow [guest qualification and launch evidence](benchmark-workflow.md)
for C1 and C2, then C4 before load. Use a fresh data root or stage the
matching profiles, review and fixtures together. Never reuse live campaign
files. The profiles are spark-cu-crown-low, spark-cu-crown-high and
spark-cu-crown-xhigh. Pick the matching profile for each job.

Check the alias nemochonk-nano, MXFP4 revision, Tekken formatter, binary
digest, four slots, 262144 context, 1048576 shared KV positions, cache
reuse, global SAM disabled and Think-Guard enabled. Capture actual MTP,
DFlash2 block 16 and EAGLE3 activation separately from configured flags.
See the [source review](../research/spark-cu-crown-1201.toml). Record
unknowns as missing. Check memory pressure, eviction and NAS reads during
warm runs. Keep raw logs and launch evidence private.

## Budget and tool gate

Use the model card sampler. Check streamed Pi and direct Chat Completions
requests for effort, sampler, tool IDs, complete JSON arguments, tool results,
reasoning separation, usage, cancellation and finish reasons. Check seed
support before treating repeats as deterministic.

| Wire effort | Tekken instruction | Default Think-Guard tokens |
| --- | --- | ---: |
| low | low | 1536 |
| high | high | 8192 |
| xhigh | max | 16384 |

The guard caps a positive allowance at 75% of reply capacity. At 2,048
tokens all three defaults cap at 1,536. Sending max instead of xhigh
changes the default to 32,768. Keep xhigh on the wire.

Use the reviewed `spark-cu` engine identity for v12.0.1. In quality-v1,
Pi and direct requests override the effort default with `thinking_budget`
of 24,576 within a 32,768-token reply. Pi compaction can lower both limits.
Keep the native per-effort default in launch evidence and the requested
override in settings. Record the evaluator revision. Older generic profiles
do not deliver this override and must remain a separate series.

Before promotion, test small and large explicit limits against the same
synthetic prompt. Check the streamed reasoning and answer channels.
This build reports completion and cached prompt totals without a separate
reasoning token count. Preserve absent counts as unknown. A response to
short budget probes does not establish exact enforcement at the full cap.

Before timing, disconnect a streaming client during an accepted batch.
Confirm cancellation releases the slot, the next request succeeds and usage
excludes undelivered tokens. The initial Spark host test failed the stop
reason assertion at tests/test_scheduler.cpp line 1316. A standalone rerun
and the complete host rerun passed. Keep the failure alongside both reruns.

## Queue and promotion

Generate each JSON manifest offline. Use the full job specifications and
preserve the planned widths. The first two stages total 34 jobs, 247 attempts.

```sh
uv run --frozen brrr plan --stage triage
uv run --frozen brrr plan --stage qualification --after triage
uv run --frozen brrr plan --stage recommended --after qualification
uv run --frozen brrr plan --stage load
```

1. Triage at C1 covers 30 jobs and 197 attempts. Check tool decisions,
   sessions, repairs and journeys. Retain all failures. Resolve broken
   streaming, cross-session state, malformed tools or missing launch evidence
   before promotion. Start a new series after changing the recipe.
2. Qualification adds full low and xhigh, Pi apps xhigh and 12 hard
   repositories at C2 high, seed 101. Inspect time to first edit, request
   counts, timeouts, strict passes and wall time. Repeat suspected load
   regressions separately at C1. One seed cannot rank effort settings.
3. Promote viable deployments to recommended repeats. Compare matched
   attempts and report passes per hour including failures and tool waits.
   Keep the six C2/C4 load jobs separate from serial latency. Report queue
   wall time, pass counts, memory and speculation telemetry when available.
4. For a preset control use a separately reviewed v12-lossless launch with
   the same weights, drafts, sampler, limits, widths and seeds. The presets
   change multiple optimizations. Attribute differences to the whole preset.

See [staged benchmarks](staged-benchmarks.md) for resume and coverage rules.
