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

## Durable campaigns

Start from two saved, representative scored pilot runs. Choose pilots with the intended evaluator revision, fixture versions, profile, concurrency, timeout, harness, toolchain and machine settings. Pilot scores stay outside the new experiment. Use the same checkout and history throughout.

```bash
campaign=$(uv run spark-eval campaign create PILOT_A PILOT_B --count 5 --seeded --first-seed 101 --target-pp 5)
uv run spark-eval campaign status "$campaign"
```

The default omits seeds on both sides. With `--seeded`, repeat 1 requests 101 by default and each successive pair increments by one. The first column is a **slot**. For example, B2 is the second repeat of B and usually shares **launch** B1 with the first repeat. Each change of launch requires an externally coordinated restart. Check the planned flags again after recording the first side of each pair. The other side will show `--inputs RUN_ID` when a frozen input digest exists. Retain the corresponding private replay file.

After coordinating access, optionally run `uv run spark-eval campaign check "$campaign" --evidence LAUNCH.toml` from a client that can reach the profile URL. This command queries model and runtime metadata via GET for the next outstanding slot. It does not generate tokens or run tool probes. Omit the evidence option for pilots without operator attestations. Missing model identity, inconsistent profile settings and missing required launch evidence fail the check. Unknown settings stay visible. A successful check cannot guarantee server state at dispatch.

Run the planned suite yourself using the original pilot options and the flags printed for the slot. For example, for a local full suite with the same default budgets as the pilots, the first two measurements could be

```bash
uv run spark-eval run full -p reference --change A1 --seed 101
uv run spark-eval campaign record "$campaign" A1 RUN_A1
uv run spark-eval campaign status "$campaign"
# After switching deployments externally
uv run spark-eval run full -p candidate --change B1 --seed 101 --inputs RUN_A1
uv run spark-eval campaign record "$campaign" B1 RUN_B1
uv run spark-eval campaign status "$campaign"
```

Replace the example IDs with saved IDs, including those from failed runs. Record an explicit retry using `campaign record "$campaign" B1 RETRY_ID --retry-of RUN_B1`. The retry stays linked and excluded from every original aggregate. Status revalidates the plan, source hashes and slot assignments on each invocation. It counts gaps against the original plan, reports unresolved cases and prints the next outstanding slot. Recording is explicit. The evaluator cannot detect omissions outside the declared plan, verify chronological execution or reconstruct lost histories. Keep the private `.local/campaigns/` directory along with the source run files. Existing plans and entries are never overwritten.

## Interpreting reliability v1

- Positive changes favor B. The paired table counts newly passing, newly failing, unchanged and unresolved outcomes per case. Repeat reports require distinct matching frozen input digests in repeat order when present. Older records can use distinct matched seed requests as weaker evidence. A matched seed does not prove deterministic inputs. Coding comparisons continue to pair by digest independent of order.
- The exploratory 95% interval resamples whole cases with replacement 4,000 times using RNG seed 101. Each sampled case retains every paired repeat and trial. The statistic is the difference in attempt-weighted pass rates, in percentage points. It describes sensitivity to task composition conditional on these launches. It cannot establish representativeness, remove shared launch effects or account for tuning on the same fixtures.
- Intervals require at least five distinct cases with some variation in paired changes. Incomplete evidence, incidents, incompatible seeds and dependent journey or session stages suppress the estimate. Repeat reports also suppress it for non-stock harnesses and frozen inputs without launch IDs. Use coding comparisons for reviewed harness exposure checks.
- For each trial position with n repeats and c successes, pass@k is `1 − C(n−c,k)/C(n,k)`. The probability all k pass is `C(c,k)/C(n,k)`. Both average over trial positions. These describe draws from the recorded repeats without replacement. They do not predict the effectiveness of an adaptive retry policy.
- Run-level standard deviation estimates observed variability. With at least five complete runs, nonzero variation and no known shared launch, the planning estimate uses `ceil((1.96 × SD / target_pp)²)`, floored at the current count. The default half-width is five percentage points. This normal approximation assumes independent, stable runs. Use a separate confirmation series and keep failed attempts.
- Failure evidence v1 assigns one primary observed category per non-pass, retaining strict failures and unresolved cases in separate columns. Unfinished attempts and explicit infrastructure or budget errors take precedence. Scope and answer-format failures precede downstream checks. Tool errors are associated observations with their own coverage count. Missing evidence stays unknown. No text, patches or traces are needed and these categories never change grades.

For saved runs outside a campaign, use `uv run spark-eval failures RUN_ID OTHER_ID` for a summary or add `--as-json` for every recorded non-pass. The Markdown table shows up to six examples per category. JSON includes only run and attempt IDs, status, category and allowlisted numerical observations. Null means the observation is unavailable. Repeated commands or reads alone cannot establish faulty planning. Open-test counts apply to the deadline and do not establish which test would have passed.
