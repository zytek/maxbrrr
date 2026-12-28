# Single-turn diagnostics and the December archive

Use these checks between an engine speed test and a Pi run. They measure whether a single response solves a problem, how long the request took, and where the completion budget went. A model can pass here and struggle with tool use. Always run the Pi suites before choosing a coding setup.

## First live experiment

Start with the separately operated Qwen4 endpoint. The December launcher at vllm revision `a3a596d` used Marlin, 8 GiB FP8 KV, disk-backed Engram, disabled FlashInfer autotuning, a 262,144-token ceiling, four slots, and native MTP depth 3 with shared indexing and Triton draft MoE. Check those settings against the running service. Client profiles cannot set or verify them. Use [operator evidence](operations.md) where available.

```bash
cd ~/git/local/maxbrrr
uv run brrr inspect -p vllm-qwen4-dec
uv run brrr run single-coding -p vllm-qwen4-dec --telemetry
uv run brrr run single-repair-quick -p vllm-qwen4-dec --telemetry
uv run brrr run single-repair-standard -p vllm-qwen4-dec --trials 2
uv run brrr run single-repair-full -p vllm-qwen4-dec
uv run brrr run single-repair-variants -p vllm-qwen4-dec
```

The first two runs reproduce the 7+4 workload. Default request timeout is 600 seconds. Default output ceiling is 8,192 tokens including reasoning. Each campaign starts with an unscored `double` warmup. A wrong warmup answer is recorded and the remaining diagnostics still run. Inspect failures even when troubleshooting low budgets. Exit 1 indicates an unsuccessful or unresolved case, a diagnostic configuration conflict, an unsupported sweep point or a detected service incident. The report survives these outcomes.

| Suite | Coverage |
|---|---|
| `single-coding` | Merge closed intervals, shortest covering window with earliest tie, dependency ordering, LRU cache. Repeat the last three after a shared 650-helper prefix with a new revision per trial. |
| `single-repair-quick` or `single-repair` | Cursor pagination, incremental UTF-8 lines, nested settings and POSIX path normalization. |
| `single-repair-standard` | Quick plus retry, TTL cache, cancellation and bounded parallel map. |
| `single-repair-full` | Standard plus JSONL, CSV, CLI precedence, dependency traversal, intervals, batches, incremental aggregation and resource cleanup. |
| `single-repair-variants` | Pagination and UTF-8 originals paired with changed APIs, distractors, different broken code and extra regression checks. |
| `repairs` | Separate Pi workflow with repository edits, tools and independent verification in four languages. |

The short December prompts stay byte-stable, so earlier traffic can warm them. Long prefixes carry a random marker. Fresh and reuse describe intent. Cached-token counters, when available, show what happened. Use the same order and cache policy, repeat trials and reverse configuration order where practical. The quick, standard and full sets overlap. Never add their scores. The family score averages within each problem before giving each family equal weight. Unresolved attempts remain in planned coverage.

## Sweep one variable

```bash
uv run brrr sweep reasoning -p vllm-qwen4 --suite single-repair-quick --levels off,low,high,xhigh
uv run brrr sweep budget -p vllm-qwen4 --suite single-repair-quick --limits 2048,4096,8192,16384
```

Each point creates an independent immutable run. A sweep writes a Markdown index under `reports/sweep-*.md`. The client sends the same fixture order and sampling settings. Only shared long prefixes get new markers. Check observed cache fractions on the frozen short prompts. Missing usage leaves budget compliance unverified. Reported over-cap responses are errors. A length stop can still contain a working implementation.

| Profile | Standalone request policy |
|---|---|
| `vllm-qwen4-dec` | High, temperature 0.6, top-p 0.95, seed 42. For the December low run copy this profile and change the effort to low. |
| `vllm-qwen4` | High, temperature 1.0, top-p 0.95, top-k 20, min-p 0, presence penalty 0. |
| `sglang-radix-dec` | Qwen3.8 27B RadixArk, medium, temperature 0. Use `--limit 4096` for the December comparison. |
| `vllm-ornith-dec` | Thinking enabled, template-default effort, temperature 0.6, top-p 0.95, seed 42. This template-default mode is standalone only. |

Standalone requests send `chat_template_kwargs.enable_thinking` and an explicit template effort unless off or template-default. Qwen4 supports off, low, high and xhigh. The local NInfer mapping translates medium to high. Hibana translates Qwen4 medium to low. vLLM Qwen4 rejects medium. Qwen3.8 uses off, low, medium and xhigh, with high mapped to xhigh on NInfer and Hibana. Selection uses the advertised model name and engine. Unknown aliases have unverified settings on individual runs and no automatic reasoning sweep. Unsupported levels appear as skipped. Check both the declared and resolved level. The mapped value is a request, and only separate runtime evidence can confirm the effective value. Observed reasoning while disabled flags a conflict. Pi uses its controlled provider and checks the outgoing effort separately, including explicit xhigh support.

Use [telemetry](telemetry.md) with the same options on each side. Both run and sweep accept `--telemetry`, `--service gb10-qwen4.service` and `--engine-log PATH`. Either extra source enables monitoring. Telemetry includes warmup, grading gaps and concurrent server traffic. Check before, minimum and after available RAM, service peak, swap, pressure, OOM events and restarts. A confirmed restart or service OOM blocks raw-speed promotion.

## Context and cache

```bash
uv run brrr run context-curve -p vllm-qwen4-dec --sizes 1,8,32
uv run brrr run context-curve -p vllm-qwen4-dec --sizes 64,128,192,240 --telemetry
uv run brrr run context-curve -p vllm-qwen4-dec --sizes 50000t,100000t,250 --limit 4096
```

Default targets are 1, 4, 8, 32, 64, 128, 192 and 240 Ki tokens. A trailing `t` selects an exact token target. At each size, place release numbers at the beginning, midpoint and end. Ask for the version tuple on a fresh prefix and a string on reuse. Then solve the same window problem and repair the overlay using deletion rules stated early. All three follow-ups reuse that prefix. This fixed order tests a warm coding workload. The earlier `cold-window` probe covers cold coding. These tasks cannot by themselves determine Pi compaction policy.

The client reserves the full output cap and 256 extra tokens against the lowest known ceiling. Unsupported points stay visible. Calibration tries the server's `/tokenize` on the prefix up to four times. Without that API, curve-prefix-v2 estimates the size using Qwen digit splitting in both copies of each line number. The old fixed tokens per line estimate could overrun the server limit. Other tokenizers can still miss the target. A pass at the requested size requires actual reported input within the larger of 256 tokens or 3% of target. The check cannot prove which parts of an input a backend retained. Read the assertions and the measured size together. An off-target answer keeps its functional verdict and has no successful timing at that size.

## Read the evidence

Read pass counts and family coverage first. Sum request durations including failures and divide by successful tasks. Compare that with generated and reasoning tokens per success. A dash means unavailable. Non-reasoning output is the difference of compatible usage counters. Visible latency medians show sample counts. Strict success requires a normal stop, bare Python and passing tests with only top-level imports, definitions or assignments. This is a structural check. It cannot certify every instruction, dependency, asymptotic bound or absence of side effects.

The functional grader accepts a single Python or untagged Markdown block, even with an absent closing fence. It rejects ambiguous blocks and never adds program logic. Answers and independent checks run inside disposable [Bubblewrap isolation](operations.md#environment-and-isolation) with a five-second grading timeout. The checks are withheld from the prompt. Submitted code can inspect the test process and the scorer is intended for ordinary generated answers. Transport failure, empty final output, formatting, execution, correctness, scope and infrastructure are recorded separately.

For Pi, first useful action means start of the first tool call that later succeeded. A successful command can still be irrelevant. Repeated reads and shell commands and automatic retries are separate. Failed test detection uses common shell command patterns and Pi's error flag. Post-failure reasoning counts later assistant usage after the first such error. No chain of thought is needed. The Pi report separates settlement, independent validation and campaign time.

## Import and regrade offline

```bash
uv run brrr import legacy-vllm --source ~/git/local/vllm
uv run brrr regrade legacy-dec-q4-high-67c6da8cf441 --grader python-v2
uv run brrr regrade all
```

Import reads compact December JSON and matches JSONL groups against the full ordered metadata, including warmup and summaries. No launcher or source script runs. Original IDs derive from the report stem and digest. Reimport can restore missing private bodies when a hash was originally recorded. A group missing during the first import stays unlinked in that record. For a corrected source create an isolated import using a different `--root`. Never overwrite the historical record.

Answer bytes stay under ignored `.local/answers/RUN_ID/`. Regrading verifies SHA-256, uses the installed fixture checks and creates a new run with a parent link. Missing or changed bodies are unresolved. Use original IDs for additional regrades. Batch mode processes all December originals. Import and regrade timestamps refer to processing. Original campaign wall times are unavailable. Original request durations are preserved. Legacy decode values remain estimates. Archived and new protocols cannot promote a raw-speed reference.

The [regraded archive](https://github.com/zytek/maxbrrr-results/blob/main/reports/archive-20261223T193931Z-af0831410b9e.md) contains 24 configurations and 240 scored attempts. Three missing closing fences account for every changed verdict. [Qwen4 high](https://github.com/zytek/maxbrrr-results/blob/main/reports/20261223T193958Z-11f02c8a2f0e.md) passed 10 of 11 coding and repair checks. All eleven answers used Markdown. Its long window solution lost the earliest tie. The nine tasks also passed by RadixArk medium took 138.43 versus 217.41 seconds. Output budgets, sampling and speculation differed, and one path task contributed much of the difference. Use this evidence to prioritize experiments.

## Live comparison order

1. Reproduce vLLM MTP3 December, then repeat with model-card sampling.
2. Hold sampling fixed and disable speculation. Compare MTP depths 1, 2 and 3, then DFlash2.
3. Compare NInfer, Hibana exact, Hibana fast, then Hibana fast with W3. Record weight, KV and draft differences separately.
4. Recheck Ornith Marlin 8 GiB and RadixArk medium with DFlash2 depth 16 as controls. Repeat at a shared cap before comparing matched task timing.
5. For contenders run agent-probe, Pi quality, agent, full and confirmation. Check stability and the context curve. Isolate kernel, autotuning, KV precision and Engram disk versus RAM changes in separate campaigns with bounded memory. Compare startup-cold and warm observations separately.

Keep lifecycle management external. No new live ranking has been established.
