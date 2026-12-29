# Concurrent workloads and Pi compaction

Use one already running endpoint. Select a single width with `--concurrency 1`, `2`, `3`, `4` or `8` for load tests. Lima supports up to four workers. Default C1. Run each width separately with the same profile, engine capacity, telemetry and input policy. The evaluator does not change server slots.

```bash
uv run brrr run parallel-speed -p vllm-qwen4 --concurrency 2
uv run brrr run foreground -p vllm-qwen4 --concurrency 1
uv run brrr run foreground -p vllm-qwen4 --concurrency 2
uv run brrr run parallel-agent -p vllm-qwen4 --concurrency 4
uv run brrr compare RUN_A RUN_B --save
```

| Suite | Fixed work and interpretation |
|---|---|
| `parallel-speed` | One warmup followed by eight pairs of short and edit requests, each capped at 128 output tokens. Aggregate generation rate spans dispatch through drain. |
| `parallel-agent` | Four repetitions of the three Pi agent fixtures. Each job has a fresh sandbox. Report independently validated tasks per hour, including failed work and grading. |
| `foreground` | Two text and two tool turns. Each wave starts C−1 independent 32K background requests before the foreground turn. Compare time to visible text or a complete actionable call. |

Fixed queues refill each freed slot. Foreground waves wait for all peers before starting the next wave. Individual request dispatch and completion offsets use the same monotonic clock. Overlap is the union of intersections with other jobs' inference HTTP intervals. Starting a Pi process or a grader cannot create inference overlap. Network and server queueing are included. Client overlap alone cannot prove simultaneous GPU execution or prefill contention.

Read the plan coverage and reliability flags first. An ignored cap, invalid background job, missing usage, wrong prompt size, unexpected reuse or missing overlap prevents a clean loaded comparison. Unknown cache state permits exploratory observations only. Compare the same foreground keys across widths in the dedicated comparison section. Ordinary per-case pairing requires equal concurrency. Repeat runs before drawing conclusions.

## Concurrent quality runs

Use [staged-v4](staged-benchmarks.md#choose-a-scheduling-strategy) to freeze an optional policy. For individual jobs use one trial with `run full --concurrency 3`, for example. A slot owns an entire independent case through grading. Pi turns stay ordered within a case. Workers start together and refill as soon as they finish, with no barrier or artificial delay. Per-case HTTP intervals measure actual client overlap. Tool calls, time to start Pi, grading and queue drain can all reduce average requests in flight.

A complete graded queue can contain incorrect answers and model timeouts. Its rate is passes divided by elapsed hours including failed attempts. Missing cases, infrastructure errors, conflicts, failed isolation or unconfirmed peak overlap exclude the queue from ranking. Keep cold and warm runs separate. To choose a width, alternate the order of paired pilots across seeds and check both the quality changes and total wall time on the available guest.

## Paired compaction trials

```bash
uv run brrr run sessions -p vllm-qwen4 --padding 64 --timeout 180
uv run brrr run sessions -p vllm-qwen4 --padding 64 --compact-at 26000 --timeout 180
```

Use the same padding on both sides. Session A and B have different release codes. B does unrelated work before both resume. Padding adds approximately the requested Ki tokens of generated repository text to that turn. Actual input depends on tokenization. The threshold is an absolute token count passed to Pi through its reserve setting. The serving ceiling and normal response cap stay fixed. Pi can reduce a tool-free request's output allowance to fit. The default keep-recent policy remains enabled.

Only a successful threshold compaction after the padded B response or before its recall response verifies the intervention. A requested threshold alone is insufficient. The report flags `compaction_unobserved` when appropriate and the CLI exits nonzero. Read the recorded pre-compaction count, post-compaction estimate, compaction seconds, summary usage and subsequent real input together. Total session time includes compaction. Provider usage can differ substantially from Pi's projected token estimate. A large retained turn can remain expensive. No default trigger is recommended yet.

## Live validation on 23 December 2026

One vLLM Qwen4 instance on an ASUS GX10 with NVIDIA GB10 was used to exercise the client. The private validation root was `.local/validation-20261223`. No result was promoted or published.

- Text, reasoning and tool SSE recordings replayed successfully. The ten speed requests and six scripted agent turns passed. Per-request cache counts and authoritative token-arrival timing remained unavailable.
- The first real Pi Python repair and its diagnostic rerun revealed a rejected assistant `reasoning` string following an edit. The bridge now accepts either supported reasoning string on assistant messages. The linked repair passed independent grading after the fix.
- Five session checks passed. The two-stream foreground run passed all eight requests with observed client overlap. Other widths were covered by simulated endpoints.
- The two 32K-padded runs retained the codes without an observed compaction. The 64K-padded run recorded a successful threshold compaction at the end of B's padded turn, before recall. Both codes were recovered. Replaying the reduced event trace confirmed the final detection rule. The subsequent input was still large.

These checks validate integration. The smoke tests ran alongside development and offline tests, so their times are unsuitable for engine rankings.
