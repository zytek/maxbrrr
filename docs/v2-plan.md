# 0.2 working agreement · draft 6

Optimize **correct work delivered per elapsed hour** under a stated latency and error budget. Keep first-pass success, speed and recovery separate. This is a development protocol, with no automatic promotion of snapshots or baselines. Preserve 0.1 in its original format. Commit changes to prompt, cases, scoring, limits, scheduler and transport as separate versioned experiments.

**Current recommendation.** Start with the [Go screen and standard panel](../pilot/README.md), three seeds and one same-effort revision for eligible misses. Use the eight-task challenge for budget stress and the five-seed variant for confirmation. The decision log preserves earlier proposals. Later entries supersede conflicting details. Real dual-endpoint timing is still unqualified.

## What to change first

Recalculated from the sibling results checkout, reports/qwen4-runtime-20261229.csv, serial_matrix=1. The 162 Spark runs spent 805 of 1,194 minutes on hard repositories, 203 on four app variants. Strix's 159 observed runs spent 772 of 1,225 minutes on repositories with three runs absent. The 19.89/23.64 h reference includes estimates for missing Strix runs. Median validated minus elapsed in qwen4-panel-attempts.csv was 0.15 s for discovery, 0.99 s for apps and 4.79 s for repository repairs against median elapsed 11.78, 52.96 and 77.53 s respectively. These deltas are proxies including orchestration. The fastest improvement comes from reducing repeated long generations. Measure Go's incremental gain separately with identical response replays.

Discovery (96 attempts per width) Infernix 73/75/64, Basalt 71/75/72 and Flash Next 76/70/67 for C1/2/4. Flash's apparent C2 throughput advantage depended on one seed. Nano lost eight high-effort hard successes across two hosts at C2, all at deadline. Preserve timeout, malformed output, request, compile, execution, semantic and infrastructure categories. Never infer engine fault from disagreement alone.

0.1 Go substitution rebuilt whitespace on a miss, ambiguous expectations changed scores, an interactive scheduler could pass despite disabled pointer events, and Luna corrected only its regression tests. Retire browser grading and model-authored test gates from the default path. Keep historical browser, tool, full repository and long-context probes opt-in and separate. A single-shot code test cannot establish agent competence.

## Decision schedule per endpoint

| Stage | Work and fixed stop | Decision |
|---|---|---|
| Simple, first 30 min | Existing short C1 stream and tool protocol probes plus two small typed exercises and two diagnostic challenges at one explicit effort. Reserve 5 min for startup and 5 for raw probes, three seeds per exercise, 90 s request cap and 20 min coding budget. | Identity, usage, TTFT, decode and wall, malformed tool or output, build, obvious semantic regressions. Partial if the budget runs out. |
| Core, cumulative 3 h target | Six standard tasks × C1/2/4 × three seeds = 54 attempts. The eight-task stress-inclusive panel has 72. Rotate width order 124/241/412 for high and 421/142/214 for low. Report after each complete block. | Paired success differences, validated throughput, tail latency, route/timeout diagnostics. |
| Confirm, cumulative 6 h ceiling | Two more requested seeds or a predeclared second effort on the same panel. Include one static revision per eligible miss in the standard policy. Decide the question before seeing outcomes. | Check reversals with repeat and leave-one-block-out, report cost of one repair including failed attempts. |
| Deep | Extra seeds, same-seed repeats, long repository, WASM and performance investigations by hypothesis. | Reproduce disagreement or ambiguity with a minimal witness. |

C1 is the anchor. At 60 s per answer, perfect packing would take 42 minutes for core, serial 72 min. At 150 s, 105–180 min. These are arithmetic scenarios. Use measured queue drains including stragglers and grading to update forecasts. Apply a monotonic stage deadline, stop admitting work at the reserve and label censored cells. Never replace slow cases or count missing coverage as a pass. Keep inputs, seeds, token cap, temperature, effort, route and deadlines matched across widths. Record realized overlap, service time, final validation time and output tokens including hidden usage when reported. One host per endpoint, no other inference load. Compare paired task outcomes and show both directions of flips. Never pool cases inside one task as independent attempts. Don't recommend a wider deployment when reliability or tail bounds are unresolved.

## Pilot and graduation gates

1. Preserve existing streaming, offline sandbox and archives while prototyping a Go controller. Measure before migrating. Use disposable isolated Linux workspaces for every compilation and run, including references. Keep credentials and expected answers outside. No Chrome in the new panel.
2. Version each exact task bundle. Review examples against typed oracles, malformed and boundary inputs, multiple correct solutions and at least three executable mutants per task. A compile error never kills a semantic mutant. Require all reference checks and all targeted mutant kills. Add independent cases after inspecting real failures, freeze a new revision and regrade all preserved answers separately. Only sanitized summaries leave private storage.
3. Score task candidates 0–2 each on unambiguous contract, oracle evidence, realistic challenge, diagnostic diversity and grading speed. Require 8/10 plus hard gates above, review ceiling/floor cases after each trial. Keep easy canaries. Avoid tuning hidden cases to a single model. Require a second implementation or differential oracle and unused variants before release.
4. Qualify two simultaneous four-lane groups with matched fixtures on Lima. This Mac reports 8 performance + 4 efficiency cores and 48 GiB. VM has 8 vCPU and 16 GiB. Reserve guest memory, cap CPU per lane, rotate group assignments. Check actual controls, memory pressure, swap, dispatch and grade p95. Compare single vs paired throughput and group skew, flag >10% skew or >15% slowdown for investigation. Never claim exclusive physical cores from guest affinity. Repeat on real endpoints before hardware comparisons.
5. Pilot Qwen4 on the named OpenRouter route once fixtures pass. Preserve all responses and errors privately. Publish observed cost coverage and independent review. Hosted load measures client concurrency, with provider batching and cache unverified. Luna is a separate reference if credit runs out. Production readiness still requires matched hardware runs.

## Decision log

- D1. Begin with single-file Go and SQLite. A Go-to-WASM guest requires a pinned runtime, ABI and startup calibration. Defer until a native twin demonstrates extra signal.
- D2. Standalone semantic grading advances first. Keep raw protocol probes and real tool-use repairs as distinct tracks to catch engine problems. Compare 0.1 via a frozen overlap panel only.
- D3. No new defaults for inference engines, new machine configuration, advertised speed claims or 0.2 release until reviewed.

### D4 · hosted core freeze after screen

The screen took 74 seconds for four calls, with the parser using 11,611 of 12,288 tokens. Freeze 24,576 per answer for the separate core, 270 s per request, three hours maximum, high effort, requested seeds 201–203, standard panel order and rotated widths above. Count all 72 attempts. A lane becomes available after validation. Grade the same retained responses on a disjoint audit set separately. The screen and one protocol smoke do not enter core statistics. Preserve client failures even when a diagnostic replay succeeds. Show provider-reported usage and cost separately from any account deltas.

## Progress after independent review · draft 2

Read [Go migration and production gates](v2-go.md) with the [pilot commands](../pilot/README.md). The latter describes what actually runs. The production requirements are stricter.

- Private evidence audit matched all 396 Nano comparison rows to traces. Of 84 hard attempts, 73 had a patch and grader log. All 73 recorded functional success under the initial rubric, 11 missed an additional requirement. Nine other attempts timed out and two hit request limits. Preserve test-authoring quality as a separate outcome, including after oracle correction.
- The 0.1 tool bridge and deployment archives stay available. First extract the direct controller and semantic tasks. Next require frozen simulation parity, operational recovery, verified isolation, provider adapters and a paired scheduler. Migrate remaining tools by measured value. Retain the Python sandbox until replacement passes the same escape, cancellation, archive and measurement tests.
- During the pilot multiple fresh SSH handshakes stalled. Use a private, per-invocation multiplexed connection with forwarding disabled for the prototype. Reject damaged replies. Exclude overlapping qualification sessions. Existing controller concurrency includes grading in each worker's occupancy. Version the future decoupled request and grading queues separately.
- Independent review led to per-lane locks, wrapped application exits, SQL schema/setup error separation, overflow and tombstone checks, bounded graphs, a scaled algorithm workload and named witnesses for all mutations. Enforced CPU set partitioning, connection lifecycle review, cancellation, complete provenance and release-grade recovery remain gates.

### Task groups and what they measure

| Group | Task | Primary / audit cases | Diagnostic value |
|---|---|---:|---|
| Simple | delta | 6 / 32 | Resets, modular counters, wide accumulators |
| Simple | merge | 6 / 32 | Tombstones, stale writes and equal revisions |
| Data | ledger | 7 / 12 | Temporal fee selection, NULLs and grouping |
| Data | lineage | 9 / 12 | Cycle-safe traversal and shortest paths |
| Implementation | parser | 21 / 32 | Quoting, Unicode source offsets and errors |
| Implementation | envelope | 16 / 18 | Library interoperability and authenticated failure behavior |
| Stateful | simulation | 9 / 12 | Fair queues, redelivery, stale tokens and expiry |
| Algorithm | algorithm | 18 / 32 | Sparse signed intervals, plateaus, ties and large coordinates |

All 92 primary cases, 41 negative controls and 182 disjoint reference checks passed at calibration. Audit cases use constructed outputs, a second algorithm or additional known answers. Passing controls can expose a flawed reference but cannot prove completeness. Historical prompt examples are never a substitute for hidden boundary checks. Use whole-task pass as the primary unit. Each failing named case is diagnostic, never fractional credit across unrelated workloads.

### Further candidates

The replica merge and leased spooler go beyond parsing, database queries, cryptography and numeric optimization. A third family would ask for a deployment schedule on a tiny dependency DAG. Check precedence, worker limits and makespan against exhaustive search, accepting every optimum. Limit to eight jobs, reject illegal duplicate placements, and test at least two valid optima. Add if the pilot has a ceiling. For WASM use a fixed host ABI, bounded linear memory and fuel plus the same functional oracle as a native twin. Measure packaging and instantiation separately. Defer until a pinned guest runtime and demonstrated incremental value exist.

For performance, first require correctness on every input, including a large independent oracle. Build once inside isolation, warm once, alternate reference and candidate on the same lane at increasing input sizes with at least five timed trials. Separate process startup, decoding and kernel time where observable. Report paired medians, dispersion and timeouts. Do not rank below timer resolution or mix concurrent host grading with this track.

### D5 · secondary confirmation

Lineage seed 201 C1 reached the 24,576 ceiling entirely in reasoning. Predeclare a separate eight-task low-effort pass at seed 201, width order 4/2/1, after high drains. Match limits, prompts, sampling and route. Include every task regardless of high outcome. This tests an effort policy in one block. It does not estimate a causal effort effect or a true repair policy. Compare all attempts and separately only pairs with trustworthy transport. Preserve missing usage and absent answers explicitly.

## Four-hour investigation window

Start 2027-01-01 11:24 UTC, report no earlier than 15:24 UTC. Keep both machines idle. Reserve the VM for one experiment at a time. Stop paid admissions on identity, authorization or funding errors and keep partial receipts. Never relabel a repeat as the original.

1. Complete high core then the single low block. Replay submitted programs with independent oracles. Reconcile missing usage and inspect disagreements before modifying anything. Measure algorithm invocation under idle guest conditions.
2. Repeat isolated calibration with counterbalanced CPU groups. Test simultaneous load across separate simulated clients, stream accounting and grade backlog. Separate the throughput penalty from the latency ratio. Preserve a red qualification if CPU isolation or paired fairness cannot be proved.
3. Stress the most useful comparison with extra seeds, a repeated control and a bounded retry. Prefer a small matched effort contrast to broad sweeps. Keep repair cost, new success and unresolved evidence separate. Include endpoint and tool protocol probes. Retain time for a slower client and bench regressions.
4. Run offline validation in isolation, independent review, re-evaluate the task selection and commit the reviewed reports. Publish achieved and pending gates, exact provenance, exclusions, risk and operating guidance. No merge or baseline promotion.

### D6 · replication and grading review after high

The first 72 high attempts have 38 semantic passes. All 38 also passed the independent holdouts. Eight needed code fence removal. Count bare delivery, normalized semantic delivery and delivery surviving the audit separately. No inferred correction of a historical grade. Continue past the first SQL exception for diagnostic reporting only. Both counters and all delivered text matched the legacy parser on 70 usage-bearing streams. The two missing usage records were a transport failure and a streamed provider error.

Predeclare low seeds 202–203 in orders 142 and 214 after the initial low 421 block. Then repeat the full high and low series once, with the original requested seeds and schedules, preserving every attempt. Estimate repeat disagreement within width before interpreting cross-width changes. Initial effort comparisons use the first series. Separate the replication because endpoint load and cache policy may vary. Each complete high or low series is at most 72 × 24,576 completion tokens plus prompts. At the observed route prices the expected cost is well under the remaining credit. Recheck after each series. Reassess coverage on server incidents, protocol drift or overrun.

New packing and upload repair candidates enter a separate revision, never the existing eight-task denominator. Grade arbitrary optimal packings by legality, exact coverage and an independent dynamic program. Use direct controls to distinguish a ceiling from a floor due to the delivery format. Maintain the fast canaries even at ceiling.

### D7 · direct v3 qualification, separate from the live replication

The live series stays fixed at direct v2 (replay checkout f6e5fcf). The next prototype computes a new identity for the worker and changes scoring. Keep code fence recovery distinct, enforce one record per line, grade every emitted SQL row set after errors, stop at the 2,000th SQLite callback of 1,000 operations and accept any legal optimal packing. Require complete checksummed exchanges before exporting successful grades. Audit adds an independent 20,000-interval case and separate repair and packing examples. Never carry a v2 grade directly into a v3 baseline.

The VM has no delegated cpuset. Retain the quota and place each sandbox on its designated CPU before applying an inherited filter that denies later affinity changes. Verify placement and overlapping lifetimes, including a subprocess trying to move. A dedicated VM session, versioned staged sources, locked lanes and CPU assignment cannot guarantee dedicated Mac physical cores. Qualify against a fixed ABBA sequence, ten cycles per class. Separately report median paired wave wall divided by solo wall and the difference between group medians on simultaneous waves. Reject >15% elapsed slowdown, >10% group skew, p95 grade wall above 2 s, any missing overlap or incorrect reference. A rejection applies to hardware comparison eligibility, not independently validated correctness.

### D8 · confirmation and repair experiment

Initial low delivered 40/72. High delivered 38/72 with two unresolved. All 78 successful submissions also passed independent checks. Hold the original eight-task scores fixed. The next revision replaces the easy canaries in the harder panel with packing and upload repair, retaining canaries in the fast screen. Run seeds 301–303 at both efforts across widths on the new panel. Do not mix task versions, effort or client protocol in a rate.

To measure recovery cost, use every resolved, failed low-effort answer from the new challenge series. Replay one additional round at the original width, after the common first pass. Compare a fresh high answer and a high-effort repair with the prior submitted source and coarse failure class. For compile errors include only compiler location and an allowlisted diagnosis. No oracle value, hidden case text, workspace, trace or reasoning goes into the request. Both arms use a shifted but matched seed, equal ceilings and reversed arm order by block. If the first response has no usable source, the repair becomes a fresh request and is labelled separately. Exclude infrastructure incidents from the eligible cohort and keep them in the original denominator. Show independent first-pass delivery, recovered and still unresolved tasks, total time and reported cost including both rounds. Label the verifier assumption. Semantic feedback needs a real executable validation gate. Do not project oracle-assisted gains to untested production work.

### D9 · updated after operator feedback and peer review

This supersedes D8 on feedback and effort. Deliver each scored task with three distinct requested seeds by default and five for confirmation. Use seeds 301–305 for the harder panel, publishing the first three as a checkpoint. Keep same-seed repeats as variability controls. The direct screen uses 198–200 on four tasks (12 calls), a 90 s request cap and 20 min stage deadline. A single smoke is for connectivity, never reported as quality.

One revision at the **original effort** is the standard recovery metric. Pass the original prompt, prior assistant answer, then this constant user message.

> Review your previous submission against the original requirements. Check correctness, edge cases, and output format. Return only the complete replacement in the originally requested format.

Keep the trigger visible. The verifier knows an answer failed, the model receives no test details. Skip missing answers and infrastructure failures. Report first pass, eligible, revised, recovered, unchanged failure, missing and eventual pass separately. Use the same token cap and seed offset 1,000. For the low-effort research run only, pair with a separate fresh generation at that offset, counterbalancing arm order. No chain of repairs or best-of-two scoring. Report high-effort static repair separately as time permits. The two-server hardware claim remains unqualified until real admission and timings.

### D10 · Go migration and new investigation window

The operator requested a Go workflow throughout at 13:02 UTC. The initial development window was later extended without a deadline. Keep v0.1.0 and the previous direct pilot commits replayable. Preserve the active direct-v3 campaign on a frozen controller and worker. Work towards a separate Go implementation of the complete direct workflow, including route admission, orchestration, scoring, reporting and the disposable Linux worker. Use system SQLite through its native API, the system Go compiler, systemd and bubblewrap. Never replace the running worker in place. The archive reader and legacy opt-in experiments can stay at the historical version until needed.

The first new challenge attempt stopped after five recorded responses. One packing solution looped when its partial choice was empty and exhausted the sandbox cgroup. The service reported exit 143 and the user journal showed an OOM kill. Keep that row unresolved under the frozen protocol. A reference may establish lane health, never change the grade. Restart under a fresh ID. Preserve both the stopped projection and the restarted trial. Later implementation must prove a block ended normally before allowing comparison, track final validation and queue drain separately, enforce the cumulative experiment deadline and account for missing repairs. Recheck isolated execution under both synchronized and staggered traffic. A paired synthetic diagnostic cannot qualify hardware.

For the new Linux worker require per-job nonce binding, enforced lane placement and quotas, a disposable workspace, capped I/O and lifetime, controls for infrastructure failures, offline positive and negative checks and a separate review of the isolation boundary. Measure replay parity using saved answers without any additional inference. Preserve both grades and explain every difference. Keep the existing worker in charge until the replacement qualifies. Any material change creates a new measurement series.

### D11 · task selection after 240 challenge attempts

The archived low and high five-seed panels used typed-v3 and an independent audit. One primary success failed two independent algorithm checks. Recalibrate typed-v4 against the original submissions. Add two wide-window examples, an executable defect and exhaustive checks for the small grid. Preserve all earlier outcomes. The two unsynchronized effort cohorts produced 71 and 73 audited passes respectively. Across the first three requested seeds each delivered 43 primary successes, distributed quite differently by width. C2 low needs replication. High C2 did not confirm the same regression.

Provisional scores apply to these tasks as a benchmark design. Each criterion ranges from 0 to 2. A 2 indicates a concrete, independently checked contract, oracle, useful scenario, differentiated failures or consistently fast grades, respectively. A 1 indicates a limitation such as weak discrimination, an unresolved check or slow tail. A 0 indicates a blocking weakness. Hard gates override totals. These are engineering judgments, separate from model scores. Revisit with a second model and the real host profiles. Counts in this table require both primary and audit on the current three-width challenge. The screen has its own counts.

| Group | Task | Contract | Oracle | Relevance | Diversity | Speed | Total | Decision |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Simple | delta | 2 | 2 | 1 | 1 | 2 | 8 | Retain wrap and null handling as a canary |
| Simple | merge | 2 | 2 | 2 | 1 | 2 | 9 | Retain tombstones and stale records as a canary |
| Data | ledger | 2 | 2 | 2 | 1 | 2 | 9 | Keep the cheap SQL health check, 27/30 |
| Data | lineage | 2 | 2 | 2 | 2 | 2 | 10 | Keep recursive SQL and cycle behavior, 23/30 |
| Implementation | parser | 2 | 2 | 2 | 2 | 2 | 10 | Keep the best discriminator, 15/30 |
| Stateful | simulation | 2 | 2 | 2 | 2 | 2 | 10 | Keep lease and queue ordering, 23/30 |
| Stateful | repair | 2 | 2 | 2 | 2 | 1 | 9 | Keep real starter-code repair, 23/30, timeout tail |
| Algorithm | packing | 2 | 2 | 2 | 2 | 2 | 10 | Keep multiple optimal answers, 24/30 |
| Interoperability | envelope | 2 | 2 | 2 | 1 | 2 | 9 | Stretch, 4/30, frequent build failures |
| Algorithm | window | 2 | 1 | 2 | 1 | 1 | 7 | Stretch only pending new primary checks, 5/30, frequent ceiling hits |

The original fixed challenge stays available for comparable measurements. For the next generation consider six core tasks, with window and envelope as a separate matched stress group. Together those two consumed 47.4% of summed request time. Real savings require a fresh, counterbalanced timing check with the shorter queue. Keep the eight-task panel for the immediate Go parity run. Never pick the best width on one seed. Compare three-seed vs five-seed direction, repeat discordance, actual time at width, first-pass losses in both directions, recovery and percent of the six-hour budget consumed.

The additional task types beyond parsing, interoperability, algorithm cost and SQLite are asynchronous state simulation, repair of a flawed resumable receiver and a certificate-style optimizer with many legal outputs. The optimizer is scored by validating feasibility and proving the submitted number of bins is minimal. WASM remains optional until a sandboxed runtime and native twin can demonstrate extra information at low startup cost.

### D12 · separate a routine panel from budget stress

Freeze two prespecified choices under hosted-direct-v4. The **standard** panel keeps repair, packing, parser, simulation, ledger and lineage in that order. The **challenge** panel inserts envelope and window after packing. Use the same effort, first three seeds (301–303), width rotation, per-request limits and isolated grading. First run the complete eight-task panel under the new worker, then test the six-task schedule as a separate development series. A shorter queue changes overlap and cache opportunities. Never splice six-task timings into the eight-task series or call a subset reanalysis an observed speedup. Five seeds are available on either. Compare only identical panels. Keep the two stress tasks for diagnosing output ceilings, slow algorithms and interoperability.

As a sizing check, replay the v3 token lengths and fixed revision cohort through the Go forecast at 60/45/30 completion tokens per second **per stream** at C1/C2/C4, adding 2 s per request and the recorded grade durations. Unknown output lengths use the maximum. All jobs run to their modeled length even if longer than 270 s. No startup, screen, offline audit, or host interference is included.

| Effort | Seeds | Eight tasks | Six tasks | Over 270 s, eight / six |
|---|---:|---:|---:|---:|
| Low | 3 | 2.10 h | 1.11 h | 13 / 4 |
| Low | 5 | 3.90 h | 1.99 h | 24 / 7 |
| High | 3 | 4.12 h | 2.32 h | 37 / 18 |
| High | 5 | 6.51 h | 3.71 h | 54 / 25 |

The three-hour direct-stage limit can bind before the six-hour workflow deadline. Even the smaller panel can censor high-effort work. For a live deployment, first estimate per-stream rates and output lengths on that engine. Predeclare a common wall budget or a separate capability series with more time. Keep timed-out and missing submissions visible. Never select a longer limit only for whichever endpoint lost. A multi-hour local result still requires a matched trial. The lifted development time limit supersedes the earlier D10 work window.

### D13 · distinguish missed budgets and semantic failures

Evidence review reproduced the GPT counts and confirmed that a primary-only comparison credited an extra low C1 pass. Preserve those fields for diagnosis. Use independently audited successes per elapsed hour and paired wins/losses before and after the single revision. Check the net change while leaving out each task and seed in turn. Keep any unverified primary success out of audited credit. In the archived challenge all fifteen requested-C4 second-round blocks actually peaked below four simultaneous requests. Whole-policy time includes these sparse queues. Never infer sustained C4 throughput from them.

Direct-v5 and recovery-v4 replace the earlier final-request shortening rule. Only send a coding request when its entire allowance and the 55 s grade and control reserve fit. Leave previously admitted work to drain. A deadline-stopped block is incomplete. Each submitted row records its full allowance. Distinguish a request timeout, a stage deadline, peer cancellation and transport failure. Keep these unresolved for semantic attribution and include their time and lack of delivery in the workload. Preserve the earlier v4 timing and the original v3 recovery cohorts under their own protocol IDs.

### D14 · large records and empty success

The first integrated direct-v4 challenge revealed a false primary pass on upload repair. A 64 KiB reader stopped before completing the largest valid request. The independent 500-chunk case caught it. Typed-v5 adds a separate legal primary input with 100 middle retries followed by the two missing endpoints. Its serialized length exceeds 64 KiB. A defect that drops the tail has to fail this specific example. A map-based test reconstructs every receipt and byte. The independent parser panel now includes a distinct comment-only successful empty command, motivated by a Luna submission that returned an object without the required array. Task prompts and the revision instruction stay fixed.

Keep direct-v4 and the original external packet cohorts immutable. Before measuring the shortened schedule, qualify the changed checks, replay the complete direct panel and blind controls, and report differences separately. Never issue an extra revision retroactively. A discovered primary miss could have changed the revision queue. Preserve the observed timing and eligibility in the original experiment. Use the new scoring and deadline identifiers for the next measurement.


### D15 · grade delivered work and control for actual concurrency

Use [the three-command workflow](../pilot/README.md). Keep the six standard tasks and three seeds. Escalate to five seeds to investigate an unstable result. Direct-v7 and recovery-v6 cover the pinned hosted route. Local-pair-v4 runs mirrored C1/C2/C4 blocks against two independently managed deployments with four isolated graders each. Rotate groups on every seed at each width. A repeated first seed at C1 gives a within-width disagreement control outside the primary denominator. The same-seed request can still yield different generations. Compare that variation with the paired differences across widths before blaming an engine.

Record primary, holdout and bare audited successes, fixed-prompt recoveries, unresolved incidents, measured overlap, service and grade queue time separately. Use the side-specific block drain for delivery rates. An invalid comparative block suppresses timing claims. A stopped recovery leaves an intact first-pass estimate if all first-pass blocks drained. The full campaign clock also includes control blocks and waits at shared barriers. A timeout is a workload miss with unknown semantic outcome. Use the slower C1 capability diagnostic to investigate the parser, window and envelope before inferring weak reasoning. Keep it outside operational totals.

The paired check mirrors solo and simultaneous C4 and binds both launch identities, worker, effort, build, primary and audit identities to the explicit comparison. Unequal reported work can conceal overload. Use the 5% per-task volume tolerance as a screening heuristic and report missing usage. Qualify again if a launch, task, worker or runner changes. Synthetic qualification cannot establish real decode behavior, independent Mac core scheduling, or the real three-to-six-hour target. Keep the 0.1 results and earlier 0.2 cohorts separate.

### D16 · typed-v6 and hold-v4

Include malformed quotes and escapes at byte zero. Bound the total spooler input and output and the largest escaped result. Distinguish an empty array, zero offset or empty string from an absent field. Validate independently written alternatives on the original ten tasks, primary and holdout controls on all twelve, and named counterexamples for every mutant. Keep the unused reserve examples away from model prompts and score reports.

Keep planner and patch optional. Planner accepts any feasible minimum-round deployment order, checked by exhaustive search. Patch accepts a replacement for one function, with its own local definitions and a host-owned driver. Compile and execute only inside the guest. The current task measures constrained editing with one submission. Tool loops, a decoder and WASM remain outside this iteration until they demonstrate extra signal.

Separate the prompt, fixtures, applicable comparator and runtime digests from the full controller build. Freeze both primary and holdout identities. A change to a shared comparator can require replay of every dependent answer. A test-only change affects provenance without invalidating grading. Use explicit historical projections and selective replay for score changes. Never reuse an answer for a different prompt.

### D17 · interpret the six-hour ceiling

At the 270-second operational cap, six tasks need at most six, three and two full service intervals at C1, C2 and C4 if slots refill immediately. Three seeds give 33 intervals. The separate six-task C1 repeat adds six more. If every answer is eligible for a review, another 33 intervals bring the service-only envelope to 72 × 270 seconds, or 5 h 24 min. The deployments overlap. This estimate excludes grading backpressure, setup, shared barriers and controller work. The initial paired screen and separate launch qualification have their own clocks. A request timeout supplies no source for a revision.

Five seeds can require 116 service intervals, or 8 h 42 min before overhead. The six-hour limit still applies. Use the three-seed run for initial decisions and five seeds for confirmation when timings support it. Report missing work explicitly. Never extrapolate this arithmetic or an isolated reference run into a live performance measurement.

### D18 · compare hosted deployments at their chosen settings

Keep the standard tasks, seeds, caps, grader and revision rule fixed. Record each model revision and single route. Qwen4 retains its explicit effort and sampling parameters. The opt-in `nano-contributor-default-v2` profile uses `mistralai/mistral-5-nano-20261217` on `mistral/contributor`, permits collection and omits the effort parameter. Accept only the catalog’s mandatory high default, shown as high in projections. Keep the requested seed. Omit temperature, top-k and top-p. Mistral rejected a top-p of 0.95 because reasoning controls it despite its listing in the catalog. Retain the rejected v1 requests as unscored evidence. No automatic fallback or retries. Use distinct private stage IDs and verify the profile on offline replay.

Nano’s `nano-default-probes-v2` keeps default reasoning even on the short speed and tool probes. A capped speed probe with no visible answer supplies no speed estimate. Compare solved tasks per measured hour with and without revision. Always show upstream failures separately and leave missing usage unknown. Report both planned delivery and performance on observed responses. A hosted comparison includes differences in effort, provider conditions, tokenization and sampling. It cannot isolate engine, precision or hardware effects.

For an alternate BF16 provider, use `qwen4-coreweave-low-v1` in a separate three-seed standard run. Match the Featherless low requests except for the provider pin. Keep 429 responses in planned delivery, report their count and compare coding quality on returned answers separately. Preserve the route in every projection. Never backfill one provider’s missing cells from another.

The separate `nano-zdr-default-v2` campaign uses the same default reasoning and probe policy on `mistral/zdr` with collection denied. A contributor account restriction can reject every generation. Stop at a probe routing or request rejection (400, 404, 422), retain the failed attempt and require explicit selection of another route.

### D19 · distinguish upstream rejection from an answer

Use an explicit `hosted-429-v1` supplement for unmetered coding requests rejected with HTTP 429. Keep the original campaign immutable except for a single-use claim. Recreate only verified requests and retain every additional response and measured overlap. Verify each answer against both graders. Reconcile one verdict per requested task, seed, width and stage. Repeated rejections never increase sample size. Newly observed direct misses follow the original one-revision policy. Keep unresolved and censored work separate. Publish supplemental answer counts alongside the original service timing, with no imputed timing for missing cells. See the [operator guide](../pilot/README.md#retry-rate-limited-coding-requests).

`hosted-missing-v1` explicitly includes one reissue of a disconnected HTTP 200 coding stream with no visible answer, usage or provider error. The original may still have cost money. Report disconnects separately from HTTP 429s. Never reissue a timeout, partial visible answer or a token limit stop through this policy.
