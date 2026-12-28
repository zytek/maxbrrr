# Testing Infernix GB10 PR #40 with Pi

See the [current controller workflow](benchmark-workflow.md) for review, evidence, replay and the screen. Run the separate tool checks alongside the four coding cases. Offline mocks do not satisfy any live pilot gate.

Updated 26 December 2026 · [Flash and Qwen4 pilot results](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-26-pilots.md)

The controller and Lima worker are qualified for one, two and four clients. The live screen isolated the Flash drafter on the existing base build. DFlash2 merits confirmation, but the repeat missed the time threshold and both draws had exact-edit misses. No default changed. The [updated PR recipe](https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/c8fd474e76417d9e15f94946d2017693d0220f98/recipes/qwen3.8-fastq.toml) now uses eight lanes and NVFP4 KV. The table below describes the earlier revision. Rebuild the deployment matrix before testing the full current branch. The base-to-PR build test and the paired tests on the PR binary remain open.

**First question — can DFlash2 make Flash Next low complete verified Pi jobs faster while retaining four full 262K windows and the reliability of MTP?** Then decide whether to adopt individual changes from [PR #40](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/pull/40), use a complete preset for a narrower workload, or keep the current deployment.

The [December results](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-day-results-2026-12-25.md) recorded 74/80 strict single-agent passes for Flash Next low, 65/80 for medium and 55/80 for Qwen4 low. Flash low used two host-cache sizes across five repeats of 16 tasks. Use these as historical checks. Establish fresh controls on the updated evaluator before judging the PR.

## When to start

Use the [framework delivery order](agentic-benchmark-plan.md#8-implementation-order-and-definition-of-done) and [paired intervention design](pi-experiment-plan.md#1-compare-a-declared-change-without-weakening-replay).

- [ ] After increments 1–4, reproduce the historical grades offline, freeze paired inputs, verify launch and reasoning evidence, and pass two unchanged pilots on the qualified Spark runner. Estimate run time and ordinary variation from the pilots.
- [ ] Pass the first live milestone with unchanged Flash low and medium. Select the low plan for the first PR screen. Keep stock four-tool Pi, prompts, tool order, grader, sampling, output limit and deadline fixed. Keep retries, hooks and adapters off.
- [ ] Before selecting a replacement, use the richer checks, mixed queue and explicit baseline comparison from increments 5–6. Reserve unseen cases for confirmation. Require the persistent-work tests from increment 7 for claims about long repository sessions.

## Pin both deployments

The tested reference was [82500f47][base]. The reviewed PR head was [a252ec7a][head]. Recheck the PR status when starting. Record any newer head or merge as a separate build and review its changes before reusing this matrix. Preserve a runnable reference for rollback.

Capture build flags, CUDA and driver versions, target and drafter digests, tokenizer, rendered template, launcher environment, TOML, CLI overrides and effective server settings. Verify the backend actually used through startup logs and draft counters. Both models use FastQ-RHT16 target weights. Check their identities even when filenames match.

| Setting | Flash Next control | Flash Next PR | Qwen4 35B control | Qwen4 35B PR |
|---|---|---|---|---|
| Lanes × max request | 4 × 262K | 4 × 262K | 4 × 262K | 8 × 262K |
| Shared KV pool | Auto, ~1,049K INT8 | 524K FP8 | 524K INT8 | 524K FP8 |
| Drafter | MTP | DFlash2 | DFlash2 IncoAI | Same |
| N-gram proposal limit | 31 | 63 | 31 | 63 |
| N-gram storage | Volume, 1 GiB cache | Volume, 16 GiB cache | Volume | RAM |
| Host prefix cache | 3 GiB | 4 GiB | 1 GiB | 4 GiB |
| Prefill chunk | 8,192 | 16,384 | 4,096 | 4,096 |
| Activations | A4 experts | A4 experts + A8 | A4 experts + A8 | Same |
| Output controls | Check effective sampler | Check effective sampler | DRY forced off, CJK allowed | CJK banned, verify DRY default |

Use the [Flash control][f0] and [Qwen4 control][q0] with the overrides above. The PR consolidates presets, so preserve the original configuration separately. Read both the [Flash TOML][f1] and [launcher][fl], and the [Qwen4 TOML][q1] and [launcher][ql]. Flash's comment says 4,096 prefill tokens while the setting specifies 16,384. Both PR launchers request `hc-i8-residual` and `qsa-blk8-pool`. Flash also requests `mxfp8-a8`, one-term A4 prefill and `INFERNIX_PREFILL_MOE_MASS_CAP=0.10`. Distinguish this [prefill routing change][mass] from the existing draft expert pruning threshold of 0.10.

## Run in this order

| Pair | Comparison | Question |
|---|---|---|
| A → B | Reference Flash control → PR binary serving the same effective MTP settings | Did the engine update alone change behavior? |
| B → C | On the PR binary, replace MTP with the matching Flash DFlash2 drafter only | Does DFlash2 help under the original context and quality constraints? |
| B → D | PR binary with control settings → complete PR Flash launcher | What does the published bundle buy for workloads that fit its pool? |
| A → finalist | Original deployment → best candidate on fresh inputs | Is the actual upgrade worthwhile? |

Start with A, B and C. For B and C keep the full KV pool, 31-token proposals and the original prefill settings. Avoid inheriting extra PR launcher defaults. If MTP or DFlash2 cannot run with those controls, record the incompatibility. If a smaller pool is required, rerun **both** sides at that size and limit the conclusion accordingly. Never attribute an A → C gain solely to DFlash2.

**Follow up only where useful.** From a fixed parent configuration, try 63-token proposals, a larger n-gram cache, then FP8 KV at unchanged capacity. Test prefill chunk size, A8, residual precision, attention pooling and expert mass pruning separately where supported. Document coupled settings as a bundle. Recheck the combined winner for interactions.

**Qwen4 is a second experiment.** Repeat the build-only comparison at four lanes, low effort and DRY off. Screen the complete PR preset separately. Compare DSpine2 against DFlash2 IncoAI at the same concurrency. For language drift, test CJK filtering alone with multilingual file contents, identifiers and exact tool arguments. Test the optional Multilingual Fix LoRA separately with CJK allowed and the screened head disabled on both sides, since the launcher disables it for the adapter. Verify activation using the [adapter checks](pi-experiment-plan.md#adapter-trials). Keep Pi-specific adapters out of this comparison.

## Evidence and decision

1. **Preflight each launch.** Coordinate GPU use and start one service externally. Keep the [memory safeguards](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-memory-incidents.md), pressure watcher and sandbox limits active. Check an exact copy, a real tool round trip, effective thinking budget and cache state. Preserve failed starts, guard stops and sandbox OOMs separately. Keep raw logs private.
2. **Screen cheaply.** Replay a Go cancellation repair, Bash defect review, clean review, evidence-heavy investigation and exact-value tool call. Inspect any new loss. Record draft acceptance, first useful action, TTFT, wall time through grading, peak memory and reasoning usage. A seed request alone does not guarantee replay.
3. **Separate speed measurements.** Reproduce the [PR protocol][bench] at temperature zero with 2,048 prompt and 128 generated tokens. Separately repeat the [local speed matrix](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-llama-benchy.csv) with 512/512 tokens at matching depths and client counts. Distinguish per-stream and aggregate throughput. Keep Pi sampling unchanged.
4. **Exercise capacity.** Check four simultaneous 32K and 120K sessions with fresh and appended turns. Verify actual overlap, reuse, correct retrieval and timeouts. Repeat the [four near-261K retrieval checks](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-windows.csv) only on configurations with enough capacity. A shared 524K pool cannot satisfy that requirement. Label it eligible for shorter workloads only.
5. **Confirm finalists.** Pair five full 16-task runs and five four-client queues per side across at least two fresh launches each. Alternate AB/BA order. Use the same frozen inputs and requested seeds 101/202/303/404/505. Report single-agent and queue results separately. Repeat medium independently if low succeeds. Keep diagnostic reruns outside the original totals.

Before scoring, record the minimum worthwhile time saving and maximum acceptable strict-pass loss for each workload. Compare **elapsed time per verified success**, charging failures and counting queue wall time once. Also show paired time on jobs both solved, gains and losses by requirement, critical misses, invalid tool calls, loops and timeouts. Keep repeats grouped by task when estimating uncertainty. If an unacceptable loss remains plausible, report insufficient evidence.

Publish a sanitized comparison under `reports/` with run IDs, configuration differences, evidence gaps, held-out results and a recommendation per workload. Keep the current baseline until an explicit decision. A faster short-context preset can qualify for that use even if the four-window deployment stays unchanged.

[base]: https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/tree/82500f47316b383ca2175419c96b8d64bdb98427
[head]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/tree/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144
[f0]: https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/recipes/qwen3.8-fastq-262k-4lane.toml
[q0]: https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/recipes/qwen4-35b-a3b-262k-4lane-524k-pool.toml
[f1]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/recipes/qwen3.8-fastq.toml
[fl]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/presets/qwen3.8-fastq.sh
[q1]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/recipes/qwen4-35b-a3b.toml
[ql]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/presets/qwen4-35b-a3b.sh
[mass]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/src/ops/offloaded_sparse_moe/cuda/moe_layer.cu#L533-L545
[bench]: https://github.com/agostino-code/Infernix-dgx-spark-gb10/blob/a252ec7a1d25ad7d537ddee9fd0c52b7b06a9144/recipes/README.md
