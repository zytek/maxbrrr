# maxbrrr

Benchmark local LLMs and inference engines on coding quality, latency, throughput and deployment cost. The CLI is `brrr`. Use a full clone for the Git-based repair benchmarks.

```sh
gh repo clone zytek/maxbrrr
cd maxbrrr
uv sync --frozen
uv run brrr --help
```

[Morning brief](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-27-morning.html) · [Benchmark findings](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-27-findings.md) · [Practical Pi prompts](docs/daily-pi.md)

Start with the [Mac and Lima workflow](docs/benchmark-workflow.md) for private LAN inference. It covers the Linux sandbox, launch evidence, paired trials and recovery. The [coding guide](docs/coding.md) shows how to compare changed setups and select a baseline. Use the [assessment guide](docs/assessment.md) to understand strict failures before tuning for speed.

See the [26 December LAN pilots](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-26-pilots.md) for a matched Flash drafter comparison, Qwen4 effort levels, tool decisions and findings from the grading audit.

Which setup finishes Pi coding work fastest on this machine, and what gets worse when we change it?

**Local evaluation CLI · 26 December 2026.** The runner connects to an existing OpenAI-compatible endpoint. Offline tests exercise installed Pi, real toolchains and isolated grading with simulated model responses. A [one-model live validation](docs/concurrency.md#live-validation-on-23-december-2026) exercised vLLM and Pi. These checks are excluded from engine rankings.

Every run records [hardware and software inventory](docs/systems.md). Use `uv run brrr machine` to inspect it. The [concurrency guide](docs/concurrency.md) covers foreground latency, Pi queues and compaction.

The [December archive](https://github.com/zytek/maxbrrr-results/blob/main/reports/archive-20261223T193931Z-af0831410b9e.md) contains 24 historical configurations regraded offline. Start with the [diagnostic guide](docs/diagnostics.md) to reproduce the 7 coding and 4 repair requests, expand to 16 repairs or compare reasoning budgets. [Optional telemetry](docs/telemetry.md) tracks speculation and memory pressure.

## Evaluate working applications and deployment cost

Use [six offline browser tasks](docs/application-tasks.md) with one-shot replies or Pi. Compare several saved runs with the [configuration matrix](docs/matrix.md), check [serving-host memory and capacity](docs/deployment.md) and inspect failures in a [private gallery](docs/operations.md#review-a-run-privately).

```sh
uv run brrr matrix RUN_A RUN_B RUN_C --html .local/comparison.html
uv run brrr deployment report RUN_A
uv run brrr gallery RUN_A RUN_B
```

## Open a comparison

The [private results repository](https://github.com/zytek/maxbrrr-results) holds sanitized runs, reports and historical write-ups. Clone it once beside this checkout to compare two archived Qwen4 runs. Open the printed HTML file locally to compare losses, wall time and token rates.

```sh
gh repo clone zytek/maxbrrr-results ../maxbrrr-results
uv run brrr --root ../maxbrrr-results history
uv run brrr --root ../maxbrrr-results html 20261223T193958Z-11f02c8a2f0e 20261223T194000Z-2cecd27938e5 --output .local/qwen4.html
```

By default runs stay in the current directory and Git ignores their output. Follow [using a separate data checkout](docs/operations.md#using-a-separate-data-checkout) to run directly into the archive. The CLI never commits or pushes.

## Start offline

```bash
uv run brrr tasks
uv run pytest -m 'not slow' -q
```

Use the [operator guide](docs/operations.md) for prerequisites, evidence, retention and troubleshooting. From this checkout, once the target endpoint is ready and available for measurement, the first useful sequence is

```bash
uv run brrr inspect --profile vllm-qwen4
uv run brrr run speed --profile vllm-qwen4
uv run brrr run single-repair-quick --profile vllm-qwen4
uv run brrr run agent-probe --profile vllm-qwen4
uv run brrr run task python-pagination-fix --profile vllm-qwen4
uv run brrr history
```

The evaluator never starts or replaces a server. Measurements need an idle machine. Use `compare RUN_A RUN_B --save` to compare saved results offline. Always review the pass counts and eligibility notes before using a timing delta.

| I want to… | Read |
|---|---|
| Graph one run or compare two from saved JSON | [Offline HTML reports](docs/viewer.md) |
| Capture a real bug from a local Git project | [Private repair capture](docs/capture.md) |
| Request an optional second opinion on a Pi result | [Blinded Codex review](docs/judge.md) |
| Walk through a comparison and see the first milestone | [Implementation plan](docs/implementation.md) |
| Decide what belongs in the first version | [Design and decision tree](docs/design.md) |
| See what a short run or a Pi task would measure | [Workloads and scoring](docs/workloads.md) |
| Understand what can be compared after an upgrade | [History and regressions](docs/history.md) |
| Reproduce or interpret an author's benchmark | [NInfer, Hibana and external benchmarks](docs/upstream.md) |

## Development plan

The [agentic coding benchmark plan](docs/agentic-benchmark-plan.md) covers grading, model and engine research, replayable inputs, remote inference hosts and coding baselines. The [macOS and Lima implementation plan](docs/macos-lima-plan.md) details the Linux runner, SSH forwarding and result collection. Both describe proposed work.

## Target use

- Pick a daily driver for one interactive Pi session. Check two and four simultaneous sessions separately. Rank interactive use by absolute foreground latency under load and unattended work by successful tasks per hour. Eight is optional.
- Recheck engine revisions, weight snapshots and setting changes against a known baseline.
- Measure generated tokens per second, time to useful output and time to a correct result. Keep coding quality and reliability visible beside speed.
- Exercise code review, bug finding, repair and longer changes. Keep routine checks small enough to run during tuning.

A first comparison should answer a concrete question such as **does switching from exact to W3 finish the same repairs sooner without losing a correct fix or introducing a false review finding?** Published numbers motivate that experiment. Local paired runs would decide it.

See [Round 1](docs/design.md#round-1-decisions), [Round 2](docs/design.md#round-2-decisions), [Round 3](docs/design.md#round-3-decisions) and [Round 4](docs/design.md#round-4-decisions).

For a model-independent memory test use `brrr bandwidth` or `brrr bandwidth --cuda`. See [clock sampling, thermal events and bandwidth checks](docs/telemetry.md#thermals-and-clocks).

See the [GB10 memory incident log and reboot checklist](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-memory-incidents.md) for the December live tests.

See the [December trial retrospective](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-live-trials-2026-12.md) for Pi outcomes, engine recipes and follow-up experiments.
See the [overnight follow-up](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-overnight-2026-12-25.md) for Flash Next, Ornith, tool accuracy and NInfer saturation.
Read the [interactive GB10 report](https://spark-eval-gb10-dec26.tech281528.chatgpt.site) or download the [standalone HTML file](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-gb10.html) for offline use.

See the [day results](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-day-results-2026-12-25.md), [day plan](docs/gb10-day-plan-2026-12-25.md), [Pi prompt notes](docs/gb10-prompt-guide-2026-12-25.md) and [llama-benchy import](docs/upstream.md#llama-benchy).

See [durable campaigns and paired uncertainty](docs/repeats.md#durable-campaigns) for repeat planning, failure summaries and reconciliation. The [private repair pack guide](docs/capture.md#private-repair-packs) includes six reproducible Git repair recipes.

Use [repository-hard](docs/operations.md#hard-repository-workloads) for twelve more demanding tasks with independent implementation and regression-test scores. The [paired Mac workflow](docs/paired.md) runs matching workloads concurrently on Spark and Strix. Inspect missed requirements offline with `brrr failures RUN_ID`.

The [repository suite](docs/repository-plan.md) exercises two fixes and two features across maxbrrr and a vendored GoAWK application. See [running and calibrating repository workloads](docs/operations.md#repository-workloads) and the [first paired Qwen4 results](https://github.com/zytek/maxbrrr-results/blob/main/docs/repository-results-2026-12-27.md).
