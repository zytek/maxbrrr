# How the authors evaluate their engines

Reviewed 23 December 2026. These findings describe published experiments and the source snapshots installed locally. They are external references. Do not mix them into measured Spark history.

## NInfer

Reviewed [06013e64](https://github.com/Neroued/ninfer/tree/06013e643f84b02ed73b3b01a21ff26dfb3aa224). The published runs used other revisions. The [serving methodology](https://github.com/Neroued/ninfer/blob/06013e643f84b02ed73b3b01a21ff26dfb3aa224/docs/performance/methodology.md) separates startup and warmup from timed requests. Public HTTP runs use loopback Chat Completions, non-streaming responses and disabled prefix reuse. These boundaries differ from a streaming Pi session with a reused prefix.

| Qwen4 test on a single GB10 | What the authors measured | Interpretation |
|---|---|---|
| JSONL saturation | 251.3 / 536.6 / 771.3 tok/s at C1 / C4 / C8 | Predictable output, thinking off, 8,192 output tokens. Useful for draft acceptance. |
| C++ copy-edit saturation | 168.2 / 385.9 / 553.3 tok/s | A fixed transformation with natural stops. No repository tests. |
| 75-request corpus | 143.5 / 272.3 / 343.8 tok/s | Includes admission, prefill and drain. Math uses thinking. Code, translation, stories and structured output use thinking off. |
| Long retrieval prompts | About 8,574 prefill tok/s at 7.7K and 7,010 at 260K | Server TTFT increased from 1.03 to 37.14 seconds. Score retrieval separately from latency. |

C means concurrent requests. C4 and C8 are aggregate rates. The [Qwen4 performance report](https://github.com/Neroued/ninfer/blob/06013e643f84b02ed73b3b01a21ff26dfb3aa224/docs/performance/qwen4-35b-a3b.md) reports zero request, CUDA or allocation failures and zero repetitive suffixes across 466 single-Spark requests. At C1, 14 of 15 code samples reached the output cap. The 177 tok/s code figure comes from these thinking-off samples. Neither a normal HTTP response nor a high decode rate establishes patch correctness.

### Accuracy and numerical checks

The [model card](https://huggingface.co/neroued/Qwen4-35B-A3B-NInfer#evaluation) uses EvalScope 1.10.0, zero-shot rule scoring, high reasoning and sampled answers. GPQA Diamond 87.12% (690/792), AIME 2026 94.44% (85/90), AIME 2025 96.67% (87/90), MMMU-Pro 76.30% (1,320/1,730), IFBench strict 45.67% (137/300). Repeats contribute to mean accuracy. A best-of-several score would answer a different question.

Those 3,002 samples ran on an **RTX 5090 with the full draft head**. The GB10 speed run used the optimized Q4 proposal head. Neither run establishes Pi tool reliability on this Spark. The [perplexity tool](https://github.com/Neroued/ninfer/blob/06013e643f84b02ed73b3b01a21ff26dfb3aa224/docs/perplexity.md) can isolate lookup-table precision effects. It cannot certify code correctness.

### What to reuse

Inspect `~/git/local/ninfer/tools/bench/` for the HTTP corpus, concurrency and TTFT clients. Verify fixture availability and server lifecycle first. One published copy-edit command points to an author's temporary file. Label a replacement fixture as a local variant. Preserve the native report and its timing definition. Reserve full corpus runs for diagnosis since the published C1 run alone took about 84 minutes. The native CTest suite requires a development build.

## Hibana

Reviewed [bf8805dd](https://github.com/sharar-project/hibana/tree/bf8805dd6ffa41e9bbc38cbfe343f035bf27e80c). The [evaluation guide](https://github.com/sharar-project/hibana/blob/bf8805dd6ffa41e9bbc38cbfe343f035bf27e80c/docs/evaluation.md) describes `tools/evaluate.py` for one managed build, `tools/h2h_pr.py` for speed comparisons and `tools/lossy_gate.py` for optimizations that can change answers.

The [lossy-change test](https://github.com/sharar-project/hibana/blob/bf8805dd6ffa41e9bbc38cbfe343f035bf27e80c/tools/lossy_gate.py) has three stages.

1. Score fixed continuations from 28 prompts. Measure top-token agreement and KL divergence against the reference. Vary reference batch shape to estimate normal numerical drift.
2. Pair prompts and measure tokens accepted per verification round, cost per round and decode rate. Confirm the speed gain exceeds noise.
3. Score the same tasks on both HTTP servers. Compare wins and losses item by item using McNemar's test. The authors reject insufficient speed evidence, significant regressions or pooled accuracy loss over two percentage points. Their speed rule requires the lower confidence bound of the ratio to exceed 1.035. Those thresholds need much more evidence than a few Pi tasks can give.

The [Qwen4 report](https://github.com/sharar-project/hibana/blob/bf8805dd6ffa41e9bbc38cbfe343f035bf27e80c/docs/qwen4.md) reports 63.9 sampled tok/s for exact DFlash2 and 102.0 for fast at C1, with thinking enabled over 18 prompts. Fast reached 236.8 aggregate at C4. On 200 items each, greedy exact vs fast scored 98.5% vs 99% on GSM8K and 83.5% vs 82% on MMLU-Pro. These samples did not establish a significant difference.

**Why test W3 separately?** A calibration of both trunk and experts reached 202.7 tok/s in-process on math but lost 8.5 HumanEval points (p = 0.003). Our [external W3 pack](https://huggingface.co/prestonlogan/Qwen4-35B-A3B-Experts-W3-GPTQ-Hibana) covers routed experts only. Test exact, fast without W3, then fast with W3 under the same acceptance settings to isolate the effect of those weights. Confirm the actual loaded profile to catch silent fallback.

The authors also run CPU and GPU checks on GB10 and periodic performance and quality comparisons. Record the tested target for each result. A green check for Flash-Next does not cover Qwen4.

## SparkBench

The [SparkBench standard](https://github.com/shawnmarck/sparkbench/blob/c532d6f3beb384f21e418d7e15df44b8fc3532f4/docs/reference/benchmark-standard.md) inspired two local experiments. Borrow the sequence of tool call, result and follow-up for [agent-probe](workloads.md#agent-probe). Borrow the repeated operation at fixed context sizes for [context-curve](workloads.md#context-curve).

Our probe checks that the result changes the next action. Our curve measures streaming events separately from full request duration. The [v2 implementation](https://github.com/shawnmarck/sparkbench/blob/c532d6f3beb384f21e418d7e15df44b8fc3532f4/scripts/spark-inference-bench-v2.py#L204-L296) sums whole follow-up request times. Keep published rates out of local decode comparisons. Q44 excludes both v2 and PBM adapters, including in M5.

## Small external checks worth considering

| Candidate | Proposed use | Limits |
|---|---|---|
| [Preston Logan's frozen suite](https://github.com/prestonlogan/Qwen4-35B-Single-DGX-Spark/tree/main/bench) | Replay simulated agent turns and tool-call checks on each endpoint | The 195.8 tok/s claim used a fork and scripted turns. Track live Pi tasks separately. |
| [HumanEval](https://github.com/openai/human-eval) or [MBPP](https://github.com/google-research/google-research/tree/master/mbpp) | Small pinned subset of executable function tasks as a coding cross-check | Review license and tests first. Run generated code in isolation. Label subsets by item IDs and avoid claims about the full benchmark. |
| [sharar-eval](https://github.com/sharar-project/sharar-eval) | Selected HTTP tasks or comparable AIPerf inputs after checking dependency cost | Hibana's optional eval group is separate from the serving install. Full suites, gated datasets and long runs stay optional. |
| Terminal-Bench through Harbor | Reference for realistic task design | Image builds and many hours of runtime exceed the routine budget. Prefer small local Pi tasks initially. |

For every import record upstream revision, task IDs, actual request parameters, scoring version, deviations and omissions. Keep a distinct label for official reproductions, adapted subsets and original tasks.

## Run the pinned HTTP subset

Use this optional cross-check for the NInfer JSONL workload on a separately operated, warmed NInfer endpoint. Agree on exclusive use and verify the intended server sampling and disabled prefix reuse first. The client never invokes the upstream launcher.

```sh
uv run spark-eval upstream run --source ../ninfer --profile ninfer-qwen4
```

The client reads only the two pinned message files under `examples/cli/messages/`. Their raw SHA-256 digests must match NInfer `06013e64`. The client sends the upstream non-streaming warmup `text_smoke_zh` with an eight-token cap, then one `scenario_structured_jsonl` request with an 8,192-token cap. Both use seed `7632647173703958409` and `enable_thinking=false`. Sampling comes from server defaults. The profile's Pi sampling controls are omitted. The upstream stochastic launcher targets temperature 0.6, top-p 0.95, top-k 20, min-p 0, presence penalty 1 and frequency penalty 0. Each `target_*` value is compared with the corresponding numeric `runtime_generation_sampling_*` observation when available. Missing or unresolved model defaults remain unverified. Known contradictions flag conflicts. These targets are never injected into the request. Use `--timeout` for the individual HTTP limit in seconds, default 600, and `--server-spec` for a [server snapshot](systems.md).

The `ninfer-jsonl-c1-v1` record identifies an **adapted subset**. HTTP time includes receipt of the full response and excludes warmup. NInfer's optional `predicted_per_second` measures server decode intervals for that response. The published saturation rate instead uses full-batch steady intervals from server logs. This check omits server lifecycle, idle barriers, in-process measurements and log analysis. The profile and discovery evidence describe the endpoint. The fixture pin alone cannot establish the running build.

A pass checks the response envelope, visible output, counters, disabled reasoning and full JSONL budget. It says nothing about the correctness of individual records. A repeated suffix is flagged using NInfer's four-repetition tail check. Reported cache hits conflict with the disabled-reuse target. If both `usage.prompt_tokens_details.cached_tokens` and `timings.cache_n` are present, they must agree. Missing timing or cache evidence remains unavailable. A failed warmup leaves the sample pending. An unsuccessful attempt or configuration conflict yields exit 1. Invalid setup yields exit 2.

## Import native evidence offline

Preserve the original report privately. Point the importer at one existing file from the pinned upstream run.

```sh
uv run spark-eval upstream import ninfer /path/to/points/POINT.json \
  --revision 06013e643f84b02ed73b3b01a21ff26dfb3aa224
uv run spark-eval upstream import hibana /path/to/scorecard.json
```

- **NInfer** accepts a v5 `run_serve_concurrency.py` point. The artifact lacks an upstream source revision so supply the exact revision only after checking how the artifact was created. It is an operator declaration. The summary retains fixture names, request seeds, limits, usage, stop and elapsed time with separate steady-state or workload rates. An empty steady interval sample has no rate.
- **Hibana** accepts a `tools/lossy_gate.py` scorecard with clean tool source at `bf8805dd` and the matching `lossy_v1` workload digest. Retained fields include arm profiles and configuration digests, available KL and top-token agreement, paired in-process decode ratio and confidence interval, served task names and pooled wins, losses, change in percentage points and p-value. Read the upstream verdict together with its stage. The projection omits individual task statistics, optional batteries and free-form reasons. Consult the private original when those matter.

Both commands create unique records in `upstream/RUN_ID.json` outside local rankings, references and ordinary run history. The native importer records the original file digest and keeps its path under `.local/upstream/`. Keep missing original parameters and machine evidence unknown. The importing host is unrelated to the native measurement. Import performs schema and consistency checks and does not independently verify the upstream verdict. Review names and machine labels before sharing. Neither command starts an engine, installs tools or runs generated code.

## llama-benchy

Use the OpenAI-compatible client from [eugr/llama-benchy at e9be3445](https://github.com/eugr/llama-benchy/tree/e9be344578cec17745066b220798b80a0d2686d3). The unrelated [nlbutts project](https://github.com/nlbutts/llama-benchy) automates llama.cpp binaries. The HTTP client works across engine types and is a better fit for already running endpoints. Keep it in its own environment. The main evaluator only reads JSON and never starts the tool or the endpoint.

Use a separate, operator-controlled launch. Set the endpoint, served model and matching local tokenizer explicitly. Run in a private directory. The client downloads a [Project Gutenberg text](https://www.gutenberg.org/files/1661/1661-0.txt) on first use. Check the source text digest, verify the tokenizer and reject a silent GPT-2 fallback. Keep provider credentials out of logs. For the December experiments, the cached text SHA-256 was `8a2f79a2f4601cfe6e25830c29c1a25c7a3d906285a989948117568f8077ab2c`.

```bash
revision=e9be344578cec17745066b220798b80a0d2686d3
uvx --from "git+https://github.com/eugr/llama-benchy.git@$revision" llama-benchy \
  --base-url "$ENDPOINT" --model "$MODEL" --tokenizer "$TOKENIZER" \
  --pp 512 --tg 512 --exact-tg --depth 0 8192 32768 65536 --concurrency 1 \
  --runs 3 --warmup-runs 1 --format json --save-result report.json \
  --extra-body "reasoning_effort=medium,temperature=1.0,top_p=0.95,top_k=20" \
  --exit-on-first-fail --emit-progress progress.jsonl
uv run spark-eval upstream import llama-benchy report.json --revision "$revision"
```

Pilot with one measured run, 128 generated tokens and depths 0 and 8192. Try C4 separately. For prefix experiments use `--enable-prefix-caching` and inspect the server's cache counters. A requested cache phase is not proof of reuse. Check actual completion lengths against server usage because exact generation asks for min_tokens and ignore_eos and support varies. The December GX10 [external comparison](https://forums.developer.nvidia.com/t/qwen4-35b-a3b-on-one-dgx-spark-agentic-quality-vs-speed-for-vllm-nvfp4-velogb10-0-8-3-and-infernix/391526) motivated the depth grid.

The [client](https://github.com/eugr/llama-benchy/blob/e9be344578cec17745066b220798b80a0d2686d3/src/llama_benchy/client.py) can reconstruct timing from usage and event timestamps. The [aggregator](https://github.com/eugr/llama-benchy/blob/e9be344578cec17745066b220798b80a0d2686d3/src/llama_benchy/results.py) estimates single-request prefill using response latency. Batched prefill runs through the last first token. Batched decode measures the interval from the earliest first token to the latest last token, omitting tokens at the first timestamp per request. Preserve single-request and aggregate rates independently. Do not equate any of these with wall time for a validated repair.

The importer stores a sanitized shape summary under upstream with source hash, operator-declared revision, requested counts, prefix phase, latency setting, mean, population standard deviation and observed sample count for each metric. Rates are tokens per second and end-to-end TTFT is in milliseconds. It rejects invalid numbers and mismatched summaries. Missing rate fields represented by null stay unknown. A shape may omit failed requests or be part of a partial report. Compare counts against the intended grid and audit progress and usage separately. The file hash links to the private original. Model names, traces and raw response data stay out of public summaries. Only Pi and local scored protocols participate in quality rankings.
