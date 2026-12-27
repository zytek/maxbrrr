# Compare saved configurations

Run this on the Mac after collecting results from both systems. Replace the IDs
with two or more distinct IDs in the same history.

```sh
uv run spark-eval matrix RUN_A RUN_B RUN_C
uv run spark-eval matrix RUN_A RUN_B RUN_C \
  --markdown .local/comparison.md --html .local/comparison.html
```

The first command prints Markdown. The second creates new files. Either output
flag also works alone. The HTML has inline charts and needs no scripts, service
or network. The command reads saved results and optional deployment evidence.
It leaves the runs and baselines unchanged.

## Read the decision

Each row describes one run in argument order. Use the same frozen inputs,
seed, evaluator revision and limits on all systems. A paired run shares a Lima
guest. Compare it with its overlapping peer from the same pair. Keep independent
runs together in a separate matrix. Use the same mode throughout, for example
`application-v1` for Pi or `application-single-v1` for one-shot application tasks.

The matrix-v1 report shows a Pareto frontier for completed, verified runs with
at least one pass each. A configuration leaves the frontier when another
passes at least as many tasks in at most the same wall time, with a strict
improvement on one of those measures. Ties stay visible. A second frontier
adds lower serving-host peak memory only when all rows have observed memory
from the same source type. This lets a smaller configuration remain an option
even if another is faster at equal quality.

The report checks every pair using the existing plan and timing rules.
Differences in workload, seed, runner, harness, evaluator, grading or limits
can make the entire selection descriptive. Incomplete runs, incidents,
conflicts, validation runs, missing attestations and unconfirmed shared runs
also block ranking. The report lists the reasons and retains every row.
Use `spark-eval compare A B` for changed dimensions. A frontier can suggest
what to repeat. It provides no uncertainty estimate or proof that one
particular configuration change caused the difference.

## Interpret the numbers

- Pass counts use the whole plan. A journey earns one pass only when all
  four stages succeed. Implementation and regression-test quality
  show passes over observed verdicts with missing verdicts counted separately.
  A dash means unavailable. Only suites reporting those verdicts contribute.
- Seconds per pass divide the recorded campaign duration by verified passes.
  This counts concurrent wall time once. Output per pass includes failed
  attempts and excludes warmup. Missing counters suppress totals. An unresolved
  attempt or zero passes suppresses all costs per pass.
- Energy per pass uses measured joules over run creation through completion.
  This window can include setup. System and accelerator readings cover
  different hardware. Mixed scopes and incidents suppress the energy ratio.
- Timing medians include failed attempts with observed values. The phase
  columns accept v1 measurements only. Parentheses
  show sample counts. Pi's first successful tool start and first visible text
  measure different events. Stream spans and recovery intervals overlap.
  Warmup request time is separate from operator-reported deployment warmup.
- NInfer prefill and decode use engine token and execution-time counter deltas.
  Other clients and warmup can affect those counters. Client decode, whole
  request, server-reported and whole agent rates have separate columns. Comparing different
  tokenizers by tokens per second can give misleading results.
- Deployment fields use measured evidence. Host peak, process or service peak
  and remaining RAM have different scopes. Use `spark-eval deployment report RUN_A`
  to inspect evidence gaps or pressure events before selecting a deployment.
