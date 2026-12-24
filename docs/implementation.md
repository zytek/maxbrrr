# Implementation plan

The first milestone answers whether a serving change improves speed on a running endpoint. Pi milestones add the evidence needed to recommend a coding setup. See the [operator guide](operations.md) for the implemented interface and environment requirements. M1 through M3.5 have offline coverage, including archived answers and standalone context measurements against simulated endpoints. [M4 queues and compaction](concurrency.md) have offline coverage and a one-model live pilot. M5 and M6 have offline coverage. Live validation across engines remains open.

See the [implementation review](implementation-review.md) for fixes, compatibility boundaries and remaining validation.

## Command-line workflow

Start with a saved profile or supply an OpenAI-compatible API base and model directly. Replace example IDs with the IDs printed by the runner.

```sh
spark-eval inspect --profile ninfer-qwen4
spark-eval inspect --url http://127.0.0.1:8080/v1 --model MODEL_ID
spark-eval run speed --profile ninfer-qwen4
spark-eval run speed --url http://127.0.0.1:8080/v1 --model MODEL_ID
spark-eval history --profile ninfer-qwen4
spark-eval compare RUN_A RUN_B
spark-eval baseline set RUN_A
spark-eval compare RUN_B --baseline
```

The first ID is the reference. Baseline selection follows the [workload and engine scope](history.md#baseline-selection). Show the resolved scope and previous reference on promotion. Require an explicit selection when ambiguous.

M2 and M3 extend the same workflow.

```sh
spark-eval run agent-probe --profile ninfer-qwen4
spark-eval run sessions --profile ninfer-qwen4
spark-eval run quality --profile ninfer-qwen4
spark-eval run agent --profile ninfer-qwen4
spark-eval run task python-pagination-fix --profile ninfer-qwen4
spark-eval run stability --profile ninfer-qwen4
spark-eval run confirmation --profile ninfer-qwen4 --trials 2
```

## Milestones

| Stage | Deliverable | Demonstration |
|---|---|---|
| M1 | Python CLI with uv, profiles, discovery, speed, cache controls, recorded engine fixtures, JSON history and references | Replay three engine protocols offline. Compare saved runs in terminal and Markdown. Explain excluded measurements and rejected promotions. |
| M2 | Pi harness, Bubblewrap isolation, four coding tasks and an independent [agent-probe](workloads.md#agent-probe) | Complete one representative repair end to end and reject a broken fix with hidden tests. Then cover all four languages and verify that each resumed session uses its own tool result. |
| M3 | All 16 tasks, review scoring, screening, paired confirmation, regression detection and stability | Catch a missed bug, false positive and failed repair. Separate retries from confirmation. Include a manually pinned real repair and check recovery under sustained use. |
| M3.5 | [Standalone diagnostics](diagnostics.md), grading, import, reasoning efficiency, sweeps and monitoring | Verify all 240 archived answers and explain changed verdicts. Exercise standalone context probes with a simulated endpoint. |
| M4 | Scheduled C1/C2/C4 queues, foreground contention and long context | Verify overlap and separate loaded latency from unattended throughput. Use the [context curve](workloads.md#context-curve) and paired Pi trials to evaluate compaction thresholds. |
| M5 | Optional Codex judging, upstream adapters and real-project capture | Reproduce a pinned [upstream check](upstream.md) separately and validate a captured case against its reference fix. |
| M6 | Offline HTML comparison viewer | Open a comparison from sanitized history without the endpoint or private traces. |

## M5 and M6 verification

- [Private capture](capture.md) replayed a real spark-eval compaction fix. The base failed two expected checks and the reference passed all three in isolation. Keep private cases out of default suites.
- [Codex review](judge.md) uses local previews and approval tied to each packet. Simulated responses exercised grading safeguards. No code was submitted to a judge during validation.
- [Upstream checks](upstream.md#run-the-pinned-http-subset) used the installed NInfer prompts against an HTTP simulator and tested both native import schemas. Live upstream reproduction remains open.
- [HTML reports](viewer.md) rendered all 48 archived and 10 local pilot records offline. The Qwen4 comparison was opened in Chrome at desktop and mobile widths. A public site and unattended scheduling are separate future work.

## M1 acceptance checks

These are acceptance criteria for the first milestone. Test the client against a local simulated streaming endpoint before measuring a live engine.

1. **Inspect.** Resolve one profile or URL/model pair. Discover advertised models and optional [engine evidence](history.md#local-discovery-notes). Report a model mismatch before sending prompts. Missing optional telemetry must leave the generic client usable. Show requested and observed context separately, including a 262,144 request served at 131,072.
2. **Measure.** Run the [speed matrix](workloads.md#speed-protocol). Test fresh prefixes across runs, intended reuse within a sequence, warmup exclusion, split streaming chunks, reasoning before visible text, tool-only output, cumulative usage and early stops. Keep missing token counts unavailable. Never count chunks as tokens.
3. **Recover.** Simulate timeout, disconnect, malformed response and interruption. Save finished attempts, the failing case and unstarted cases. Display coverage out of ten. Flag a missed time target separately from a hard timeout.
4. **Persist.** Save a versioned JSON manifest and per-case evidence under an immutable run ID. Generate terminal and Markdown views from that record. Test with synthetic secrets and private paths to verify that shared files contain only allowlisted fields. Keep generated raw artifacts ignored.
5. **Compare offline.** Match suite revision, case, trial, canonical prompt hash, cache scenario, concurrency and limits. Show settings and measurement-source differences before deltas. Flag unmatched cases and incompatible counters. Use 100 × (candidate / reference − 1) for comparable nonzero references. Show the unit and whether higher or lower is better.
6. **Protect references.** Test missing, ambiguous and explicitly selected references. Apply [measurement eligibility](history.md#measurement-eligibility). Include a negative test where all ten requests finish but one tool response is malformed, and another where incompatible counters prevent a decode comparison. Keep a record of the previous selection.
7. **Replay recorded protocols.** For vLLM, NInfer and Hibana, use sanitized recordings of discovery, text, reasoning, tool calls, usage and errors from controlled public prompts. Preserve event order, chunk boundaries, relative timings, engine revision and expected parser results. Review allowlisted fields before tracking fixtures. Mark missing or unsupported cases explicitly. Keep simulated examples distinct from actual recordings and exclude replays from performance history.
8. **Reject misleading comparisons.** Simulate a stream delivering 511 tokens together and the final token 10 ms later. The apparent 51,100 tok/s must be ineligible for decode comparison while elapsed time remains available. Test changed reasoning accounting and incompatible stop conditions. Replay a reduced context and a dropped tool after failure. Verify each fallback has a separate identity and the original failures remain visible.

For the first live pilot, measure the same warm configuration twice with independent prefixes to check the protocol. Calibrate variation over additional unchanged runs. Then change one setting externally and repeat. Keep other GPU workloads out of the measured interval where possible and flag interference. M1 never starts or reconfigures a server.

## Worked example

These figures are invented for design review. Suppose the only intended change is a speculation setting. The two profiles share weights, prompt protocol and serving ceiling.

| Evidence | Reference A | Candidate B | Interpretation |
|---|---:|---:|---|
| M1 short coding median decode | 100 tok/s | 125 tok/s | 25% higher |
| M1 warm follow-up median TTFT | 400 ms | 480 ms | 20% slower, warning |
| Later Pi repair, both pass | 80 s | 60 s | 25% less elapsed time |
| Later Go cancellation repair | 5/5 pass | 4/5 fail | Required regression test missing |

**At M1**, investigate the latency warning and repeat the speed measurement. The result says nothing yet about coding correctness.

**With Pi evidence**, first-attempt success fell from 2/2 to 1/2. Only one task qualifies for the paired time comparison. Keep the existing coding baseline. Repeat the disputed repair up to twice per side within budget, retaining the first failure and its workspace. If A is offline, mark its retries pending. Report any mixed outcomes as intermittent. Even if retries pass, require [paired confirmation](history.md#confidence-and-confirmation) before a daily-driver recommendation. Compare C2 and C4 independently for foreground and unattended work.

## Planned memory checks

A window of low memory during Hibana startup triggered systemd-oomd before the first request. The steady-state resident size alone misses concurrent compiler processes, graph capture and pool allocation. A future operator preflight should do the following.

- Keep separate cold startup, warm startup and serving peaks, keyed by machine, engine build, weight and draft revision, cache layout, total pool, concurrency, context and build parallelism. Include unsuccessful starts, unavailable observations and measurement intervals.
- Compare Linux MemAvailable and the service cgroup's remaining allowance with expected incremental usage and a configurable desktop reserve. GB10 shares CPU and GPU memory. Avoid adding the two totals or counting swap as free RAM. Include memory pressure, recent swapping and OOM events.
- Report uncertainty for unknown configurations. Suggest bounded pools or smaller batches. Check again before each batch and stop scheduling if headroom vanishes. Keep launcher and server control outside the evaluator. Never stop unrelated workloads or drop caches.
