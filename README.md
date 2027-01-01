# maxbrrr

**Version 0.2.0** measures how many coding tasks a deployment solves per elapsed hour. Compare first attempts, recovery after one fixed revision and throughput at one, two or four simultaneous requests. Start with the [operator guide](pilot/README.md) and [changelog](CHANGELOG.md).

The [0.3 proposal](docs/v3-plan.md) covers multi-turn projects, diagnostic recovery and performance tests. Its schedules and acceptance criteria are open for review.

## Run the Go evaluator

Use a Mac with Go 1.26 and a [prepared Lima worker](docs/guest.md). Keep one controller per dedicated worker. From the repository root, stage the isolated graders and run the offline checks.

```sh
bash pilot/setup.sh
./brrr qualify
```

For live comparisons, copy [the example configuration](pilot/pair.example.json) to `.local/v2/pair.json`, supply two existing deployments and follow the [operator guide](pilot/README.md#run). The evaluator never starts an inference server.

```sh
./brrr run screen .local/v2/pair.json
./brrr run check .local/v2/pair.json
./brrr run standard .local/v2/pair.json
./brrr report STANDARD_ID CHECK_ID
```

Use the printed IDs in the report command. Check timing eligibility before ranking hardware. The [protocol decisions](docs/v2-plan.md) explain the limits of each comparison. Keep original histories private, export reviewed summaries separately and choose new 0.2 baselines explicitly.

## Frozen 0.1 evaluator

The remaining sections describe the historical Python workflow. Use `v0.1.0` for the frozen evaluator or the revision named by a run for replay. See [version and results notes](docs/operations.md#comparing-01-and-02) before comparing measurements.

Benchmark local LLMs and inference engines on coding quality, latency, throughput and deployment cost. The CLI is `brrr`. Use a full clone for the Git-based repair benchmarks.

```sh
gh repo clone zytek/maxbrrr
cd maxbrrr
uv sync --frozen
uv run brrr --help
```

Start with the [Mac and Lima workflow](docs/benchmark-workflow.md) for private LAN inference. It covers the Linux sandbox, launch evidence, paired trials and recovery. The [coding guide](docs/coding.md) shows how to compare changed setups and select a baseline. Use the [assessment guide](docs/assessment.md) to understand strict failures before tuning for speed.

The runner connects to an existing OpenAI-compatible endpoint. Offline tests exercise Pi, toolchains and isolated grading with simulated model responses.

Every run records [hardware and software inventory](docs/systems.md). Use `uv run brrr machine` to inspect it. The [concurrency guide](docs/concurrency.md) covers foreground latency, Pi queues and compaction.

Start with the [diagnostic guide](docs/diagnostics.md) to reproduce the 7 coding and 4 repair requests, expand to 16 repairs or compare reasoning budgets. [Optional telemetry](docs/telemetry.md) tracks speculation and memory pressure.

For a matched C1/C2/C4 deployment check use the [width panels](docs/width-panels.md) and [concurrency research](docs/concurrency-reliability-research.md). The report separates task grades, queue time and simulated validator retries.

Use `uv run brrr plan` to print a [staged qualification plan](docs/staged-benchmarks.md) without contacting a model. It includes two-worker hard repositories. Quality runs use the same ceilings at every effort and report which attempts exceeded their previous limits.

For the full local Qwen4 reference, `uv run brrr plan --stage baseline` emits the 139-run manifest for each machine, including both app modes, a hard repository C1 control and separate load trials. Verify numeric DRY zero on Infernix before scoring. See [the operating notes](docs/operations.md#local-qwen4-baseline) for evidence checks and model card amendments.

## Evaluate working applications and deployment cost

Use [six offline browser tasks](docs/application-tasks.md) with one-shot replies or Pi. Compare several saved runs with the [configuration matrix](docs/matrix.md), check [serving-host memory and capacity](docs/deployment.md) and inspect failures in a [private gallery](docs/operations.md#review-a-run-privately).

```sh
uv run brrr matrix RUN_A RUN_B RUN_C --html .local/comparison.html
uv run brrr deployment report RUN_A
uv run brrr gallery RUN_A RUN_B
```

See [OpenRouter comparisons](docs/openrouter.md) for optional provider-pinned hosted references. The [results archive](https://github.com/zytek/maxbrrr-results) keeps measurements, source research, tested configurations and Codex analyses separate. Validate them offline with `uv run brrr --root ../maxbrrr-results archive check`.

## Start a new series

Use the [private results repository](https://github.com/zytek/maxbrrr-results) for reviewed measurements. From this checkout, prepare a fresh data directory once.

```sh
gh repo clone zytek/maxbrrr-results ../maxbrrr-results
git archive HEAD profiles research fixtures | tar -xf - -C ../maxbrrr-results
uv run brrr --root ../maxbrrr-results history
```

An empty history is expected before the first run. Put `--root ../maxbrrr-results` before each command to use that checkout. Without it, runs stay in the current directory and Git ignores their output. The CLI never commits or pushes.

After collecting two comparable runs, use their IDs from `history` to [open a comparison](docs/viewer.md). Choose a baseline explicitly after reviewing reliability and [measurement eligibility](docs/history.md#measurement-eligibility).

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

See [durable campaigns and paired uncertainty](docs/repeats.md#durable-campaigns) for repeat planning, failure summaries and reconciliation. The [private repair pack guide](docs/capture.md#private-repair-packs) includes six reproducible Git repair recipes.

Use [repository-hard](docs/operations.md#hard-repository-workloads) for twelve more demanding tasks with independent implementation and regression-test scores. The [paired Mac workflow](docs/paired.md) runs matching workloads concurrently on Spark and Strix. Inspect missed requirements offline with `brrr failures RUN_ID`.

The [repository suite](docs/repository-plan.md) exercises two fixes and two features across maxbrrr and a vendored GoAWK application. See [running and calibrating repository workloads](docs/operations.md#repository-workloads).
