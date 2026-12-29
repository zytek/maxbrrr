# Qualify a deployment before the long comparison

Use `staged-v3` for a new model, engine or recipe. Each stage adds work to the same frozen comparison. The qualification target is about two hours of measured work on the original Qwen4 deployments. A slower model can take longer. Finish the selected jobs and retain failures.

## Generate the next queue

Run from the evaluator checkout. These commands only print JSON. Save the manifest in a **new** private campaign directory and pin the evaluator, profiles, model, route, launch, sampling and effective thinking budgets beside it.

```sh
uv run brrr plan
uv run brrr plan --stage recommended --after qualification
uv run brrr plan --stage extended --after recommended
uv run brrr plan --stage load
uv run brrr plan --stage baseline
```

The default is the complete qualification round. Use `--stage triage` for an earlier checkpoint, then `--stage qualification --after triage`. Without `--after`, campaign stages include all preceding work. The queue order keeps earlier stages as exact prefixes. Only use `--after` for a fully completed stage on the same recipe. For a partial run, resume the original manifest from its controller checkpoints.

For a controller that consumes the campaign's four-column JSON queue, generate the same selection with `--format queue`. Each row is `[suite, concurrency, seed, effort]`. Alternatively, iterate over `plan(stage, after)` from `maxbrrr.benchmark_plan` and use each job's `specification()`. Keep a copy of the full manifest. The compact queue omits budgets and grader settings. The controller must apply them, including the shared quality limits. Do not feed it to a controller that hardcodes different caps. Never redirect output into a running campaign's plan.

## Choose a scheduling strategy

The default `--strategy planned` preserves staged-v3. The other strategies emit staged-v4 with explicit widths and the same grading and quality allowances. Keep the chosen strategy and overrides fixed across hosts, efforts, promotions, resume and coverage checks. These commands produce plans offline.

```sh
uv run brrr plan --stage baseline --strategy hybrid
uv run brrr plan --stage baseline --strategy hybrid --suite-width expansion=2 --suite-width application=2
uv run brrr plan --stage recommended --strategy serial
uv run brrr plan --stage recommended --strategy parallel --workers 3
```

| Strategy | Full, expansion and both app modes | Hard repositories |
|---|---|---|
| planned | C1 | C2 plus the baseline C1 control |
| hybrid | Full at C1 for 101–103, then C2 for 104–105. Expansion and both app modes default to C1. | Same as planned |
| serial | C1 at every seed | C1 |
| parallel | C2 at every seed, or force C3 or C4 with `--workers` | C2 |

Hybrid accepts one `--suite-width NAME=N` per suite for `full`, `expansion`, `application` and `application-single`, with N from 1 through 4. Overrides apply after the serial controls, seeds 101–103 for full and 101 for the other three suites. Set `full=1` to hold coding work serial. Choose widths from an explicitly identified earlier pilot. The planner never consults changing history while a queue runs.

Probes, tool decisions, quick repairs, sessions and journeys stay serial. Dedicated mixed-agent load tests always retain their C2/C4 widths, including the six at the end of baseline. Use the extended stage or earlier for a purely serial run. Forced strategies omit the additional hard C1 control from baseline, leaving 138 jobs and 1,047 attempts. The standalone load plan and historical `--original` plan require the default strategy.

Use the width in each row with `run --concurrency` or `paired --concurrency` on supported suites. Omit the option for serial-only suites. Keep one suite active per endpoint. Qualify the combined guest width for paired jobs. Two C2 jobs fit the four-worker Lima guest. Run C3 and C4 separately by host. A paired C1 run measures one stream per endpoint and still shares the guest. Keep standalone timing controls separate.

For staged-v4 the coverage check splits measured time and prior-limit counts by suite and width. Compare timing within a width. Use the serial controls for latency, then report passes, timeouts, tokens and validated tasks per hour separately for each loaded group. Confirm a suspected regression by running the same seed at C1 and keeping both records. Fixed-deadline failures under load are part of the result. Do not combine different widths to satisfy a same-width repeat or baseline requirement.

## Choose a stage

**Counts are per deployment. All hours below are historical C1 estimates from the original selection, available with `--original`. The current C2 and unified budget policy has no measured runtime yet.** Hours sum recorded suite time, including failed attempts and in-run grading. Setup, pauses, separate load checks and confirmation are additional. Historical measurements use the December 29 Qwen4 snapshot with Spark DRY 0.8. The original OpenRouter reference only covers the first two stages.

| Stage | Runs | Attempts | Spark hours | Strix hours | Hosted hours |
| --- | ---: | ---: | ---: | ---: | ---: |
| triage | 30 | 197 | 0.42 | 0.39 | 0.55 |
| qualification | 34 | 247 | 1.77 | 1.91 | 2.16 |
| recommended | 118 | 855 | 9.29 | 10.29 | — |
| extended | 120 | 879 | 11.54 | 13.40 | — |
| load, independent | 6 | 96 | — | — | — |

- **Triage** runs agent-probe, tool-decisions, sessions, single-repair-quick, expansion, full and journey at high for 101–103. Add low and xhigh on the first three suites at 101, plus journey xhigh for 101–103. Check tool integrity, isolation, stalls and complete journeys. Separate integration faults from repeatable model failures.
- **Qualification** adds full low and xhigh, Pi apps xhigh at 32K per turn and all 12 hard repositories at high, each at 101. Use this to decide whether to invest in the candidate. A single repository seed cannot rank effort settings.
- **Recommended** fills all seven triage suites at low, high and xhigh for 101–105. Include hard repositories at low and high for 101–103 and xhigh for 101. Include 32K single-reply apps at high and 32K Pi apps at xhigh for 101–103. Screen overlaps full. Use screen separately to diagnose setup. The selected app settings cannot separate mode and effort effects.
- **Extended** adds xhigh hard repositories for 102 and 103. Use this when comparing new model families or when xhigh on long tasks matters. Confirm close or unstable choices with 104 and 105 on both sides, a fresh launch and an independent fixture. Keep adaptive results separately labeled.
- **Baseline** includes the extended stage, fills both application modes at low, high and xhigh on 101–103, adds a hard C1 control at high on 101 and includes the six load jobs. This gives 139 runs and 1,059 attempts per host. Use this stage for the new Qwen4 reference. The first 34 jobs are qualification. Run C4 on one host at a time. Never append the separate load queue again.
- **Load** runs mixed-agent at C2 then C4 on seed 101 at all three efforts. Check capacity across hosts before each width and verify actual overlap. Use a matched C1 mixed-agent control for a scaling study. Serial full uses the same fixtures in another order.

Freeze inputs once per suite, seed, width and budget. Replay the same bundle across efforts and comparable deployments. Recheck fixture hashes and effective budgets. Timeouts apply per request or Pi process, including each journey stage. A Pi request limit applies per process. Both application modes use the integrated application-v2 grader. Keep the original and selected browser checks, screenshots and review history. The planner emits the required contract and rejects incompatible grades or caps. Record any separate thinking cap. If a target cannot honor a setting, create a separately labeled comparison with common supported settings. Treat hosted processing and spend as separate operator decisions.

## Check coverage offline

Select one schema-validated result per planned job for one deployment in a separate directory. Include failed and blocked attempts. Supply the selected paths explicitly or use a directory containing **only** that selection.

```sh
uv run brrr plan --stage qualification .local/selected/*.json
uv run pytest tests/test_benchmark_plan.py
```

The check compares exact schedule coverage, attempt counts, completion, deadlines, recorded caps, app grader, deployment fields and replay digests across efforts. It reports measured hours. For new selections, `previous_limits_by_suite` also gives seconds, attempts, passes, passes within the previous deadline and a split of those passes by previous limits (within, exceeded or unknown). Only the original selection can infer a missing Pi request limit from the historical default. Check the full cumulative plan again after promotion. Review the evaluator revision, actual engine settings, per-case fixtures, launch evidence, service failures and hosted routing separately. The check neither selects baselines nor certifies quality.

## Repository C2 and matched allowances

Repository-hard uses C2 through the extended stage. The baseline adds one matched C1 measurement per host. A direct run without a width uses C1 and the same new ceilings. These commands illustrate a new campaign on already configured endpoints.

```sh
uv run brrr run repository-hard --concurrency 2 --seed 101 -p infernix-qwen4-xhigh --runner lima --target spark --evidence spark.toml
uv run brrr paired --suite repository-hard --concurrency 2 --seed 101 \
  --left-target spark --left-profile infernix-qwen4-xhigh --left-evidence spark.toml \
  --right-target strix --right-profile halogen-qwen4-xhigh --right-evidence strix.toml --dry-run
```

Substitute reviewed profile names and evidence files. Qualify four guest workers for a paired C2 run. The two workers on each host draw from one 12-task queue. Each task has a fresh workspace, test tree and agent. Journey turns remain sequential. The separate mixed-agent load schedule still uses C2 and C4.

## Shared quality allowance

Use the same reviewed launch for every effort and quality suite. The default `run` and `paired` commands record `quality-v1`. Every scored probe, tool decision, session step, repair, coding task, journey stage, repository task and application uses these ceilings, including mixed-agent C2/C4.

| Scope | Maximum |
| --- | ---: |
| Direct request or Pi process, excluding independent grading | 1,200 seconds |
| Model requests per Pi process, including compactions | 96 |
| Total tokens per reply | 32,768 |
| Thinking tokens within that total when enabled | 24,576 |

The ceilings leave at least 8,192 tokens for visible output and tools if thinking reaches its cap and the engine honors both requests. They do not force a minimum response length. Pi requires at least 131,072 context tokens and may reduce a tool-free compaction request, scaling the thinking ceiling accordingly. Check server support for `thinking_budget_tokens` independently. Keep unsupported routes and observed mismatches visible. A hosted provider may ignore the field or reject a request.

Speed, foreground, stability, context curves, explicit padding or compaction diagnostics, sweeps and the unscored preflight retain their own protocols. Use `run --original` or `paired --original` for prior suite defaults or custom limits. Replay restores the original policy automatically. Use the pinned evaluator for historical C2 experiments. Start a fresh series when changing allowances.

### Reading previous limits

The report, comparison and matrix separate passing attempts within previous limits, those exceeding at least one, and those with insufficient evidence. Read the time-only pass count even if token usage is unavailable. Each overrun names the attempt and dimensions. A journey row represents one stage. Score the complete journey separately.

| Historical comparison | Seconds | Total per reply |
| --- | ---: | ---: |
| Agent probe and tool decisions | 90 | 2,048 |
| Sessions | 90 | 16,384 |
| Standalone coding and repairs | 600 | 8,192 |
| Selected 32K application arms | 600 | 32,768 |
| Other Pi tasks, including hard repositories | 600 | 16,384 |

Pi previously allowed 64 requests per process. For a known historical thinking limit that differs by suite, include an optional top-level `previous_thinking_budgets` map in the hashed launch evidence, for example `{"single-repair-quick": 6144}` for the original Spark experiment. Use values from the actual comparison deployment. Otherwise use the reviewed probe allowance or the attested launch allowance when compatible with the previous total. Missing evidence stays unknown.

Result evidence stores `previous_<dimension>_limit`. Attempt metrics store `previous_<dimension>_exceeded` for time, requests, output and reasoning as applicable. A value of 1 means strictly over, 0 means at or below and null means unknown. `previous_limits_exceeded` combines these flags. Compare the largest individual response, including reasoning, with the old total. Grading and setup outside the measured request or process do not count against that deadline. These are observed overruns. They leave the score intact and cannot predict how a capped run would have behaved.

The historical 53–56% reduction comes from scheduling fewer jobs, especially hard repositories and app variants. It includes no C2 gain. Longer attempts and the larger Pi compaction reserve can change runtime and behavior. Measure the qualification round before forecasting a new deployment.

## Disclosing departures from the reviewed recipe

Keep the operator's attested `thinking_budget` as the original allowance, never replace it with the requested override. The report, comparison and matrix explain the launch allowance, requested caps, changed concurrency and rationale. Check actual engine evidence separately. The evaluator does not reconfigure a server.

For Qwen4 on Infernix, the operator must launch with `--dry-multiplier 0` and verify the live process. Unified runs and their coverage checks require numeric zero. A missing value, a Boolean and 0.8 all fail. The evaluator never modifies a server.

For a changed DRY multiplier include the actual numeric `recipe.dry_multiplier` in the hashed launch snapshot. Also include top-level `baseline_dry_multiplier` and `dry_change_reason`. For example, Spark's original campaign used 0.8, and the copy regression experiment used 0 with reason `exact-copy-regression`. Other supported reasons are `matched-control` and `operator-experiment`. When the baseline is absent the report shows the observed value only. Preserve the original recipe digest, changed digest and operator evidence separately. Never silently pool results from different recipes.

### Verification boundaries

Coverage summaries for the baseline and load stage split time and prior-limit counts by suite and concurrency even with the default strategy. Review actual reported reply overruns as configuration conflicts. Compare each Pi sidecar row to its recorded request allowance when present, falling back to the run allowance for older histories. A missing usage counter leaves enforcement unverified.
