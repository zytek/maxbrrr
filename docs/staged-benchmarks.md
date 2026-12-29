# Qualify a deployment before the long comparison

Use `staged-v2` for a new model, engine or recipe. Each stage adds work to the same frozen comparison. The qualification target is about two hours of measured work on the original Qwen4 deployments. A slower model can take longer. Finish the selected jobs and retain failures.

## Generate the next queue

Run from the evaluator checkout. These commands only print JSON. Save the manifest in a **new** private campaign directory and pin the evaluator, profiles, model, route, launch, sampling and effective thinking budgets beside it.

```sh
uv run brrr plan
uv run brrr plan --stage recommended --after qualification
uv run brrr plan --stage extended --after recommended
uv run brrr plan --stage load
```

The default is the complete qualification round. Use `--stage triage` for an earlier checkpoint, then `--stage qualification --after triage`. Without `--after`, campaign stages include all preceding work. The queue order keeps earlier stages as exact prefixes. Only use `--after` for a fully completed stage on the same recipe. For a partial run, resume the original manifest from its controller checkpoints.

For a controller that consumes the campaign's four-column JSON queue, generate the same selection with `--format queue`. Each row is `[suite, concurrency, seed, effort]`. Alternatively, iterate over `plan(stage, after)` from `maxbrrr.benchmark_plan` and use each job's `specification()`. Keep a copy of the full manifest. The compact queue omits budgets and grader settings. The controller must apply them, including the 32K app overrides. Do not feed it to a controller that hardcodes different caps. Never redirect output into a running campaign's plan.

## Choose a stage

**Counts are per deployment. All hours below are historical C1 estimates from the original selection, available with `--original`. The current C2 policy has no measured runtime yet.** Hours sum recorded suite time, including failed attempts and in-run grading. Setup, pauses, separate load checks and confirmation are additional. Historical measurements use the December 29 Qwen4 snapshot with Spark DRY 0.8. The original OpenRouter reference only covers the first two stages.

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
- **Load** runs mixed-agent at C2 then C4 on seed 101 at all three efforts. Check capacity across hosts before each width and verify actual overlap. Use a matched C1 mixed-agent control for a scaling study. Serial full uses the same fixtures in another order.

Freeze inputs once per suite, seed, width and budget. Replay the same bundle across efforts and comparable deployments. Recheck fixture hashes and effective budgets. Timeouts apply per request or Pi process, including each journey stage. A Pi request limit applies per process. The 32K application-v2 jobs require the separate campaign evaluator with those capabilities. The base application-v1 runner cannot substitute for them. The planner emits the required contract and rejects incompatible grades or caps. Record any separate thinking cap. If a target cannot honor a setting, create a separately labeled comparison with common supported settings. Treat hosted processing and spend as separate operator decisions.

## Check coverage offline

Select one schema-validated result per planned job for one deployment in a separate directory. Include failed and blocked attempts. Supply the selected paths explicitly or use a directory containing **only** that selection.

```sh
uv run brrr plan --stage qualification .local/selected/*.json
uv run pytest tests/test_benchmark_plan.py
```

The check compares exact schedule coverage, attempt counts, completion, deadlines, recorded caps, app grader, deployment fields and replay digests across efforts. It reports measured hours. A missing explicit request limit assumes the evaluator's default. Check the full cumulative plan again after promotion. Review the evaluator revision, actual engine settings, per-case fixtures, launch evidence, service failures and hosted routing separately. The check neither selects baselines nor certifies quality.

## Repository C2 and matched allowances

The staged plan schedules every repository-hard job at C2, including qualification. An explicit run without a width retains historical C1 behavior. These commands illustrate a new campaign on already configured endpoints.

```sh
uv run brrr run repository-hard --concurrency 2 --seed 101 -p spark-xhigh
uv run brrr paired --suite repository-hard --concurrency 2 --seed 101 \
  --left-target spark --left-profile spark-xhigh --left-evidence spark.toml \
  --right-target strix --right-profile strix-xhigh --right-evidence strix.toml --dry-run
```

Substitute reviewed profile names and evidence files. Qualify four guest workers for a paired C2 run. The two workers on each host draw from one 12-task queue. Each task has a fresh workspace, test tree and agent. Journey turns remain sequential. The separate mixed-agent load schedule still uses C2 and C4.

| Repository C2 effort | Seconds per task | Pi requests per task | Total tokens per reply | Thinking tokens within total |
| --- | ---: | ---: | ---: | ---: |
| low and high | 600 | 64 | 16,384 | 12,288 |
| xhigh | 1,200 | 96 | 32,768 | 24,576 |

Identical request ceilings on both machines allow a fair comparison at a given effort. Thinking uses part of the total. Less thinking leaves more room for answers and tool calls. The client can reduce tool-free compaction requests and scales down their thinking allowance too. Verify that each serving engine accepts and honors `thinking_budget_tokens` before drawing conclusions. A small context fails closed. Keep at least 65,536 tokens for low/high or 131,072 for xhigh.

The change combines extra xhigh time and requests with more room per reply. It tests a deployment policy. It cannot isolate the effect of effort alone. Original repository failures were dominated by request and time stops, with no recorded length stops in the matched four-seed analysis. Keep the 16K C1 results as historical evidence. For an isolated comparison, run a separately labeled experiment holding all other variables fixed.

## Disclosing departures from the reviewed recipe

Keep the operator's attested `thinking_budget` as the original allowance, never replace it with the requested override. The report, comparison and matrix explain the launch allowance, requested caps, changed concurrency and rationale. Check actual engine evidence separately. The evaluator does not reconfigure a server.

For a changed DRY multiplier include the actual numeric `recipe.dry_multiplier` in the hashed launch snapshot. Also include top-level `baseline_dry_multiplier` and `dry_change_reason`. For example, Spark's original campaign used 0.8, and the copy regression experiment used 0 with reason `exact-copy-regression`. Other supported reasons are `matched-control` and `operator-experiment`. When the baseline is absent the report shows the observed value only. Preserve the original recipe digest, changed digest and operator evidence separately. Never silently pool results from different recipes.
