# Running repeated comparisons

Use the [repeat methodology](history.md#repeat-methodology) to select a workload, number of repeats and success criteria before looking at outcomes. Pick two configurations A and B. Keep their profiles, model builds, harness, grading checks, context policy and limits fixed within each side. Record any intended differences between sides.

## Schedule

```bash
uv run spark-eval repeat plan quick
uv run spark-eval repeat plan routine --seeded both --first-seed 101
uv run spark-eval repeat plan targeted --count 12 --seeded a
```

The planner prints tab-separated rows with the repeat number, side, launch label and flags to add to `run`. It performs no discovery or inference. Quick checks provide one run per side. Routine defaults to five per side and targeted to ten. Use `--count` for more. A targeted plan helps investigate one task. Confirm findings with a fresh full suite and keep its scores separate.

Routine order starts A1, B1, B1, A2, A2, B2. Move to a fresh server externally when the launch label changes and keep it for consecutive rows with the same label. Record the actual launch label with `--change`. This is an operator declaration. The evaluator cannot verify restarts. Apply the same warmup policy on every launch.

For example, the first two pairs of the routine plan above translate into these commands, each with its own immutable run ID. Replace `reference` and `candidate` with local profile names. Execute only the rows for the currently served endpoint.

```bash
uv run spark-eval run full -p reference --change A1 --seed 101
# After switching to B
uv run spark-eval replay RUN_A1 -p candidate --change B1
uv run spark-eval run full -p candidate --change B1 --seed 102
# After switching back to A
uv run spark-eval replay RUN_B2 -p reference --change A2
```

Replace RUN_A1 and RUN_B2 with the IDs from the preceding fresh row. [Replay](replay.md) reuses the same generated inputs within each pair. Use one invocation per row. `--trials` repeats tasks inside a single run, sharing one requested seed and suite wall time. It does not create independent run records. Retain every result including nonzero exits. For a single configuration, follow just the A rows, including the planned restarts.

## Seed handling

- `--seeded none` is the plan default for unknown or unsupported endpoints. Choices `a`, `b` and `both` opt specific sides into requests. Other sides get `--unseeded`, which removes any seed from the profile for that invocation.
- `run --seed N` overrides the profile seed on every generation in the run, including subsequent Pi turns. The CLI accepts 0 through 2,147,483,647. Omitting both flags preserves the profile. Overrides are recorded in `settings.seed_override` and requested values in `settings.seed`. Diagnostic rechecks carry the same explicit override.
- **Seed effectiveness stays unknown.** A server may ignore a seed or apply its own default when omitted. Each fresh Pi task still uses a new trial marker. Session values, batching, cache state and tool results can differ. The report checks requested seeds and frozen input digests independently by position. If the server rejects seeds, retain the attempt and start a separate unseeded series. There is no automatic retry.
- Supported commands include the Pi coding suites, `task`, `parallel-agent`, `sessions`, [journey](journey.md), `agent-probe` and the standalone coding, repair and context suites. Greedy speed and stability workloads keep their existing protocols.

## Offline report

```bash
uv run spark-eval repeat report RUN1 RUN2 RUN3 RUN4 RUN5 --expected 5
uv run spark-eval repeat report A1_ID A2_ID --against B1_ID --against B2_ID --expected 2
```

Supply real saved run IDs in repeat order, one `--against` per B run. Redirect Markdown output to a fresh report file to retain it. `--expected` sets the planned number of runs **per side**. Without it the larger supplied group sets the count, so gaps common to both sides are invisible. A missing run adds one suite of unresolved attempts. Missing result files, duplicate IDs, validation runs, changed fixture plans and incompatible budgets are rejected. Keep each concurrency and workload in its own report. The report compares recorded configuration within each side, excluding launch labels, seed values, changing evidence timestamps, source hashes and observed client peak. It cannot detect unrecorded server changes.

Read per-run scores and the per-case pass counts together. The denominator includes every planned attempt. Errors, pending steps, interruptions and missing prerequisites stay unresolved. The report uses median and minimum–maximum run wall seconds, plus **sum of all run wall seconds divided by total passes**, including time spent failing. It withholds suite timing aggregates for incomplete or conflicting groups and displays a dash for seconds per pass when nothing passed. The first useful tool latency is the start of the first tool that completed successfully, measured from Pi launch. The table shows its sample count and the slowest observed attempt time before independent grading. Dashes indicate missing or withheld metrics. Queue wall time comes from the full run because overlapping attempt times cannot be summed.

This is descriptive evidence. Review individual records for changed dimensions, hardware and tool failures. No score here promotes a baseline.
