# Controlled coding references

Run these commands offline in the controller checkout. Keep private replay bundles under
`.local/replay` alongside the portable run records. Only the references and their run IDs
belong under `baselines/`. The raw-speed selector remains independent.

## Compare

```sh
spark-eval coding compare A1 A2 --against B1 --against B2
spark-eval coding compare B1 B2 B3 B4 B5 --baseline interactive-c1
```

Use a fresh input bundle per original repeat, replay each on the challenger and preserve
the seed policy. List order does not determine pairing. Comparisons verify the private
input records against the current workload. They require a shared suite, job sequence,
fixture and budget, and a consistent configuration per side. Different deployment
dimensions are listed. A changed initial request digest can include a deliberate model or
reasoning change. Matching workload inputs cannot establish byte-identical adaptive
requests, deterministic generation or cold caches.

Read the loss column before the total. The per-case table counts only matched workloads.
The two headline summaries include **every** supplied attempt, including failures.
Seconds per strict pass charges each campaign's entire measured duration once, including
grading and failed jobs. Zero successes have no cost estimate. The paired median uses
only jobs both setups passed with timing evidence. An increase of 10% raises a warning
and 20% flags a candidate slowdown. Inspect the first-useful-action coverage, per-run
spread and sensitivity to the largest case contribution. Use `repeats` for additional
run-level detail. This is descriptive evidence. A single pair or repeated trials of the
same problem cannot establish general superiority.

### Check whether the speed result depends on a single repeat

With at least two matched bundles, `coding compare` counts how often the candidate
cost less, more or the same per pass. It then removes each pair of runs in turn,
recalculates each arm's **total wall seconds divided by total passes** on the
remaining bundles and reports the range of percentage changes. Negative values
favor the candidate. A concurrent queue contributes its wall time once. A journey
counts as one success only when all four stages pass. The range describes the
observed repeats. It cannot establish a confidence level or generalize to unseen
tasks. A range crossing a deployment threshold calls for more repetitions.

An otherwise complete review awaiting adjudication gets two hypothetical outcomes.
The lower bound gives every open decision to the candidate and none to the
reference. The upper bound reverses those assumptions. These bounds leave the
strict headline and promotion checks unchanged. A pair whose direction depends on
judgment is uncertain. Zero confirmed successes on either side make that pair's
cost undefined. If any omission leaves zero confirmed successes in either arm,
the report withholds the range instead of dropping the omission.

The sensitivity check requires matching input digests and requested seeds.
Incomplete jobs other than documented pending reviews, conflicts, known service
incidents, missing launch evidence or unverified queue concurrency suppress it.
Absent optional telemetry remains explicitly unknown. Include interrupted runs
in the operational ledger even when a separate clean replay succeeds.

For nonstock Pi harnesses every eligible job must show at least one modified
request and a validated stream for every such request. Numbered reads also need
a recorded labeled read. For example and schema, review and clean jobs qualify,
while other jobs must report zero treatment counters. Partial exposure, missing
counters or an invalid harness digest block qualification. Stream validation
alone cannot show that the engine enforced the schema.

## Select or restore a reference

```sh
spark-eval coding propose interactive-c1 A1 A2 A3 A4 A5 \
  --session S1 --confirmation C1 --reason initial-lima
spark-eval coding promote PROPOSAL_DIGEST
```

Replace IDs with your own. Choose `interactive-c1` for full runs (one trial),
`unattended-c2` or `unattended-c4` for the fixed mixed-agent or parallel-agent queue with the matching
observed client peak. Use `--engine` on propose and baseline comparison for a separate
per-engine reference. Each reference needs five or more distinct frozen runs on at
least two operator-identified launches, a passing sessions run, and the two-trial
confirmation suite on the same setup. Require reviewed preflight, complete jobs and
passing-check evidence. Unresolved jobs, conflicts, session leaks and recorded engine
incidents block selection.

On replacement, replay both the original repeat inputs and the confirmation inputs.
A newly lost strict job, even at equal total score, blocks replacement. Investigate
latency warnings, changes in individual checks, session evidence, tool traces and expected
deployment differences before promoting. The short public reason label and immutable
source digests are recorded. Promotion revalidates the evidence under a lock, checks the
prior selection and atomically appends to the history. To restore an earlier qualifying
reference, propose its IDs again with a fresh reason, compare against the current
selection and promote explicitly. The same loss checks apply.

This selects a controlled benchmark reference. The current confirmation suite reuses
core cases and adds a real repair. Daily-driver adoption also needs an independent
held-out workload and a personal Pi trial. These commands do not certify either one.

## Calibrate a small screen

```sh
spark-eval coding pilot A1 A2 B1 C1
```

Use a scored `screen`, replay it once without changes, then replay its inputs
on candidate deployments. Keep the two controls first. This command verifies
each private input record, the workload, seed and control dimensions. A known
change in the first control requests blocks calibration. Missing hashes and
operator evidence limit attribution. Keep launch reuse and warm caches in the
experiment notes. Subsequent requests can diverge immediately.

`pilot-v1` shows strict grades, open jobs, out-of-clock probes, time per
strict pass, the first useful tool latency and its coverage, tokens and calls.
The control spread uses the faster control as denominator. The paired median
is a change in validated job times among shared passes. Compare the failures
separately. A deadline costs its full measured time. A transport error or a
pending judgment suppresses comparative cost for that run. Any diagnostic
recovery requires verified private answers and reruns the original static
checks. See [assessment](assessment.md) and [service diagnostics](sidecar.md).

One bundle repeated across launches tests repeatability. It supplies no
independent task replication. Use `coding compare` on new matched bundles for
decisions. A pilot cannot select a baseline.

The net change on resolved pairs omits pending and unmatched jobs. It may
differ from subtracting confirmed totals. A parse failure hides dependent
checks in both individual reports and paired gain/loss columns. A changed
harness with zero eligible jobs is a negative control. Its raw timings
remain visible but cannot establish a treatment effect.
