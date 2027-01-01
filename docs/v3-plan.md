# maxbrrr 0.3 proposal · coding over time

**Draft for review.** The [0.2 operator guide](../pilot/README.md) describes the released tool. This document proposes experiments and acceptance criteria. No new profile, budget, billing permission or baseline takes effect when the plan merges.

**Which concurrency level and recovery policy deliver the most verified working changes within the operator’s time and cost limits?**

Start with diagnostic recovery and one five-turn scheduler. Keep the 0.2 direct panel as a control. Add a task only when it reveals a useful failure or changes a deployment decision. Introduce autonomous tool use after the scripted version can be replayed and graded reliably.

## Decisions for this PR

| ID | Proposed starting point | What would change the decision? |
|---|---|---|
| D1 · Routine workload | Keep the six standard tasks. Pilot two harder tasks in a separate panel. | Existing extended tasks already separate the intended deployments at acceptable cost. |
| D2 · Recovery | Compare one diagnostic follow-up with one generic review and one fresh retry on the same failures. | Feedback rarely applies, leaks grading information, or costs more than the work it saves. |
| D3 · Journey score | Publish final correctness, intermediate progress and regressions separately. Continue after a bad edit. | A requirement cannot be graded independently or a later prompt assumes success. Rewrite that scenario. |
| D4 · Concurrency | Run the three-seed direct sweep at C1/C2/C4. Start routine journeys at C4 on qualified hosts. | A paired journey replay shows unstable delivery, saturation or an invalid timing control. |
| D5 · Performance | Score speed only after correctness. Keep runtime optimization optional. | Repeated measurements distinguish actual improvements from runner noise. |
| D6 · Scope | Ship guided work first. Keep agentic work experimental and separately budgeted. | The tool loop passes the same isolation, replay and runtime gates. |

Record accepted decisions here with the evidence, date and protocol version. Keep rejected alternatives and the reason for changing them.

[Baseline](#1-establish-what-02-already-measures) · [Recovery](#2-compare-recovery-policies-on-the-same-mistakes) · [Journeys](#3-test-three-five-turn-journeys) · [Hard tasks](#4-pilot-harder-work-and-runtime-optimization) · [Agents](#5-add-controlled-agentic-work-after-guided-validation) · [Budget](#6-keep-the-first-decision-within-six-hours) · [Implementation](#7-build-verify-and-release-in-stages)

## 1. Establish what 0.2 already measures

The hosted trials found two different failure patterns. A fixed review repaired some Qwen4 low answers. Nano repeatedly returned the same invalid SQL and Go field names. A host sleep interrupted three streams in one C4 block. These observations motivate tests of feedback and timing integrity. They cannot establish that a particular model, engine or width caused the difference.

- Freeze evaluator and results at their respective `v0.2.0` tags. Record the actual evaluator, worker and task digests for every older run. Preserve the [0.2 decisions](v2-plan.md) and original evidence.
- Keep the 12-request coding screen separate. The standard comparison is six tasks × three requested seeds × C1/C2/C4 = **54 first attempts per deployment**. Keep the six local C1 repeats, eligible fixed revisions and hosted probes in their own denominators. Five seeds are a confirmation run. Predeclare whether the first three are reused.
- In a separate calibration run, exercise the existing **capability** panel (parser, window algorithm, envelope) and **extended** panel (deployment planner, rolling quota repair) at C1 with three seeds. These are currently paired local profiles with 900 seconds and 24,576 tokens per request. A hosted implementation needs a separate profile and parity tests. Keep results from different schedules separate.
- For each task publish audited passes, failure types, budget stops, missing responses, median service and grade time, and what the independent checks caught. Compare a matched short and long allowance before calling a timeout a capability gap. Nine hundred seconds alone cannot resolve an output cap.
- Review whether the harder work introduces a failure mechanism missed by the standard panel. Retain cheap canaries even at ceiling. Move consistently budget-bound tasks into diagnostics. Confirm any selection on new outputs before treating the selected panel as a benchmark.

## 2. Compare recovery policies on the same mistakes

### Build a frozen cohort

Start with the saved, verified 0.2 answers. Select every primary failure with complete source, matching task and worker identities, a reproducible failure and permission to send that source to the target. Log omissions by reason before studying follow-ups. Never synthesize missing output. An audit-only failure remains a missed delivery. Hidden checks must never decide whether to offer feedback.

Fork each eligible attempt from its saved parent. Keep branches independent and hide the other branches’ outcomes. The prompt, task, original seed, width, deployment and source digest identify a parent. Pair follow-up seeds across policies, rotate order and cap each branch at one model answer. Keep equal effort, allowance and route except for the declared intervention. Re-run the control in the same experiment when comparing timings.

| Policy | Input to the model | Eligible cases |
|---|---|---|
| Generic review | Original task, previous answer, existing [fixed prompt](../pilot/recovery.go) | All cohort parents |
| Fresh retry | Original task in a clean session, new requested seed | All cohort parents |
| Compiler or SQL diagnostic | Generic review plus one normalized compiler or SQLite preparation error | Reproducible build or prepare errors |
| Public test feedback | Generic review plus one failing example from a separate public suite, expected and actual output | Publicly reproducible semantic failures |
| Effort escalation | Generic review at one predeclared higher effort | Supported settings on the same deployment |
| Model escalation | Generic review on a predeclared stronger or complementary model | Approved transfers only |

First pilot the first four policies. Test escalation later on a fresh cohort. Compare each treatment with controls restricted to the same eligible parents. Report both the proportion eligible and the proportion recovered. A policy with no eligible cases has no measured recovery rate.

### Feedback and decision rules

1. Produce diagnostics from a pinned toolchain in the isolated worker. Use a fixed ordering, a bounded message and normalized paths. For SQL, use the public schema and public data only. No private inputs, expected answers, case names, grader code or raw stderr in prompts.
2. Keep public feedback fixtures, primary scoring fixtures and audit fixtures separate. Test with sentinel strings in the hidden sets, adversarial compiler output and oversized logs. Fail closed if diagnostic provenance is ambiguous.
3. Report paired wins, losses and ties, unresolved calls, extra seconds, tokens, cost and audited recoveries. Divide incremental cost and time by recovered tasks only when recovery is nonzero. Keep the original first-pass result visible.
4. Lock a policy by **observable** failure class, then test it prospectively on new seeds. Include detection, queueing, initial work, review and validation in end-to-end time. A retrospective union of successes across policies is only an upper bound.

## 3. Test three five-turn journeys

Every journey starts from a small frozen, locally buildable Go repository. All submissions in a session share its conversation and working tree. Each turn introduces a user request, a public interface and additive acceptance requirements. Keep future requests hidden. The same script must make sense when every previous answer failed.

| Turn | Scheduler · state transitions | Repository maintenance · existing CLI | SQLite service · data integrity |
|---|---|---|---|
| 1 | Enqueue and claim by priority, breaking ties by insertion order | Fix pagination across duplicate timestamps in an existing export command | Create accounts and record transfers with integer balances |
| 2 | Support delayed jobs and cancellation using a virtual clock | Add filtering without breaking cursor stability | Add idempotency keys and replay the same transfer safely |
| 3 | Add retry backoff with a fixed maximum attempt count | Add a second output format through the existing library and CLI | Migrate a populated v1 database, preserve rows and support repeat migration |
| 4 | Handle cancellation followed by a late worker failure without resurrecting a job | Resume a partially written export without duplicates or omitted records | Recover from injected failures halfway through a transfer or migration |
| 5 | Reduce work for 100,000 scheduled events while preserving ordering | Stream a large export with bounded buffering and unchanged small-output behavior | Add a reconciliation query, including empty accounts and reversals |

**Build the scheduler first.** Specify the event order, tie policy, retry formula, cancellation semantics and bounds up front for each applicable turn. Use a simple independent state machine on small traces, generated adversarial sequences and checked large traces. Make turn four a reproducible requirement, never a claim that the model introduced a particular bug.

For maintenance, supply a tiny multi-file project with an existing regression suite and a separate reference implementation. Compare decoded records and cursor behavior. For SQLite, verify schema invariants, committed state after reopen, conflicts, conservation of balances and rollback under deterministic fault injection. Accept multiple valid implementations. Do not compare SQL strings or source formatting.

### Turn contract

- Pin the starting tree, editable paths, user messages, public tests, task version and per-turn budgets. Derive and save turn seeds from the requested session seed. No shared writable state across sessions.
- In guided mode request a bounded list of replacement files with relative paths. Validate the whole edit before applying it atomically. Preserve untouched files. Reject path traversal, links, duplicate paths and writes outside the declared set. Keep harness files read-only.
- Persist a syntactically valid edit envelope even when the code fails to compile. If the envelope is invalid, keep the previous tree, record a failed edit and tell the model what was applied. Never silently roll back to the last passing version. A rejected edit cannot earn new work credit from the old tree.
- Run the current and still-applicable earlier requirements against the new snapshot. Explicitly version any superseded requirement. Grade each requirement with primary and audit cases. Feed back only the predetermined public summary. Save the tree digest, transcript digest, evidence and verdict before advancing.
- For an interrupted request, preserve the pre-turn state. Reissue eligible missing work from that exact state under the selected policy. If the state is unverifiable, stop only that session and mark downstream work unobserved. Measure the impact on planned delivery. Keep cutoff, invalid answer and infrastructure outcomes distinct.
- Fix the context policy before running. Start with full visible history, the current tree and a reserved output allowance. Reject overflow explicitly. Test truncation or summarization only as separate experiments. Never replay hidden reasoning.

### Grade the trajectory

| Metric | Unit and denominator |
|---|---|
| New work | Newly introduced requirements passed on both fixture sets / newly introduced requirements due |
| Retention | Previously passing requirements still passing / previously passing requirements still applicable and observed |
| Regression | Previously passing requirements now failing / same observable transitions as retention |
| Recovery | Previously failed requirements fixed on a later observed turn / eligible failed requirements, counted once each |
| Final delivery | Sessions passing every final mandatory requirement / planned sessions, with missing sessions listed separately |
| Clean journey | Sessions passing every turn at introduction and retaining all applicable requirements / planned sessions |
| Efficiency | Final verified sessions per elapsed hour, cost per completed session, token growth by turn and time to first working snapshot |

A compile failure makes affected executable checks fail. A worker failure leaves checks unknown. Show missing transitions alongside every rate. Never turn five correlated turns into five independent trials.

**Example.** A session passes A, adds B but breaks A, then restores A and retains B. That records one regression, one recovery and a successful final state. The clean-journey score is zero. Keep optional optimization results separate from mandatory behavior.

For example, after a scheduler lease is cancelled at tick 8, send a stale failure for that lease at tick 9 and request the next job at tick 10. The cancelled job must stay absent. Check that the stale failure also leaves an unrelated job’s priority and retry count unchanged. Vary identities and event ordering in the audit. Keep this public example out of both scoring sets.

Before promoting a journey, compare against a single prompt containing the cumulative final specification on the same starter project. Match total budgets where feasible and report actual resources. A separate control can send the current snapshot and accumulated requirements without chat history to test the value of conversation state.

## 4. Pilot harder work and runtime optimization

Rank candidates after the 0.2 pilots. Start with **incremental recomputation** and **transactional migration** if they add coverage. Reuse an oracle between a standalone task and a journey only with different fixtures. Disclose related tasks and never count them as independent evidence of generalization.

| Candidate | Independent check | Defect the check must catch |
|---|---|---|
| Incremental computation | Compare each update with full recomputation of a dependency graph | A transitive dependent retains stale data after a delete |
| Transactional migration | Compare normalized schema and data before and after restart, failure and retry | Partial commit or duplicated rows after restart |
| Dependency resolution | Exhaustively enumerate small version domains and verify any valid optimal certificate | A greedy choice violates a transitive constraint |
| Event reconciliation | Compare a canonical event fold with bounded permutations and duplicate delivery | Replaying an out-of-order reversal applies it twice |
| Optimize working code | Match all original and scaled outputs against the same oracle | A fast shortcut drops equal-priority jobs or a final partial batch |

Score each candidate 0–2 on contract clarity, independent verification, practical relevance, new diagnostic signal and grading cost. Publish scores and exclusions. Propose 8/10 for promotion, with no exception for ambiguous semantics, failed controls or unsafe execution. Require two independently written valid solutions, three targeted incorrect implementations and a minimized witness for each defect. A compiler error cannot substitute for killing a semantic defect.

### Performance track

Extend the existing [window profiling diagnostic](../pilot/profile.go). Supply a correct, deliberately slow starter. Keep an optimized reference for calibration. Freeze the input sizes, distributions, generator seeds, toolchain, lane, CPU and memory envelope before collecting candidates.

1. Require both correctness panels, then verify every timed output. Include small, boundary and large workloads. Record failures and timeouts with no speed credit.
2. Build once per implementation. Report build time separately. Run one warm-up and at least seven measured pairs, alternating which binary runs first. Use a quiet dedicated lane without simultaneous inference grading. Keep data transfer and process startup in a documented end-to-end clock. Label any separately instrumented algorithm clock.
3. Publish median paired starter time divided by candidate time per size, dispersion, peak memory when measured and absolute milliseconds. Keep model generation cost separate. Calibrate with identical binaries and a known slowdown. Suppress rankings below the measured noise floor or when reference behavior drifts.
4. A faster wrong solution never wins. Report correctness, runtime and resources separately. Decide whether an optimization is worth generating at a stated number of future executions.

## 5. Add controlled agentic work after guided validation

| Mode | What the model controls | What is held fixed |
|---|---|---|
| Direct | One answer to a standalone task or complete final specification | Starting files, request, output allowance |
| Guided | One edit per scripted user request | Prompt order, public feedback, workspace and checks |
| Agentic | Inspection, edit, public test and finish actions within each user turn | Same guided project, user prompts, final oracle, tool contracts and declared budgets |

Start with `list_files`, `read_file`, `search`, `apply_patch` and `run_tests`. The latter runs one pinned public test command. No arbitrary shell, network, guest credentials or access to scoring fixtures. Restrict reads and edits to the virtual project. Keep the durable state in the controller and materialize disposable copies inside isolation. Enforce file, byte, process, time and tool-output limits externally. Require independent sandbox review before live execution.

Pilot at most eight tool calls per turn and a shared turn budget covering all model requests and tool execution. Stop on explicit completion, budget exhaustion or a repeated identical action with unchanged state after a fixed warning. Grade the last accepted snapshot even on exhaustion, preserving the stop reason. Measure valid calls, repeated calls, tests before completion, false completion claims, tool latency, context growth and verified work. Compare guided and agentic modes on matched sessions with identical total budgets. Record protocol incompatibilities as such.

For cache experiments, freeze chat serialization, launch recipe, prefix and workload order. Compare an operator-prepared cold run with a warm repeat, then interleave independent sessions. Record time to first streamed and first visible token, prompt and completion tokens, cached counts when available and observed overlap. Missing cache counters stay unknown. A hosted speed difference alone cannot identify a cache effect.

## 6. Keep the first decision within six hours

The following are proposed **wall-clock allocations** for a qualified unchanged setup. They are hypotheses to test on Spark and Strix. The released commands have independent clocks. A combined 0.3 schedule needs a shared deadline and an explicit coverage forecast.

| Phase | Target | Routine scope per deployment |
|---|---:|---|
| Screen | 15–30 min | Existing screen, emit results immediately |
| Standard | 60–120 min | Matched C1/C2/C4, three seeds, relevant controls and one fixed revision |
| Hard | 45–60 min | Two preselected tasks × three seeds at one fixed width |
| Guided journeys | 60–90 min | Three scripts × three seeds × five turns at one fixed width |
| Recovery | 30–60 min | One preselected alternative on a bounded cohort, sharing the initial answers |
| Total | **210–360 min** | Includes required grading and reporting for the selected work |

**Publish an interim decision at three hours.** Include coverage, failure categories, verified successes and what is pending. If the run finishes earlier, publish immediately. The 210-minute lower target describes a complete routine run. Reserve enough time for validation before admitting another full unit. Only call a routine run complete when all scheduled first attempts, required controls, journey turns and eligible follow-ups have terminal records and every gradable answer has both verdicts. Show unresolved outcomes alongside coverage. Drain admitted jobs, report any overrun and leave skipped work explicit. Publish total operator time including setup, calibration and live checks separately. A new launch needs fresh qualification before any hardware ranking.

- Use [recorded service times and the forecast](../pilot/forecast.go) to simulate queue refill, grading backpressure, audits, barrier waits, context growth, sparse revisions and slow tails. Compare prediction and actual wall time. The 0.2 standard worst-case service allowance alone can approach 5 h 24 min. A full calibration pass through the two existing longer C1 panels could consume another 15 × 900 seconds, or 3 h 45 min per deployment. Keep it outside the routine clock. Do not promise every panel fits.
- Lock a reduced schedule before starting if the forecast exceeds six hours. Move extra recovery arms, added hard tasks and then additional journey scripts to follow-up in that order. Preserve three seeds per retained task. Never drop a slow result after observing its verdict. Label incomplete or reduced coverage. Offer a separate deep run for five seeds, the full recovery matrix, long allowances, optimization, width confirmation and agents.
- For journeys, keep turns serial inside each session. Run up to four independent sessions per endpoint, refilling whole sessions in a frozen order. Nine sessions require at least three waves at C4. At 270 seconds per turn, three full five-turn waves already imply 67.5 minutes of service before overhead. The 60-minute target requires faster answers. Record actual occupancy and tail time.
- Use one Go controller on the Mac and two disjoint four-lane Lima groups. Mirror task and seed assignments, rotate groups at block boundaries and require a common drain before swapping. Preserve the [paired controls and thresholds](../pilot/README.md#report). Recheck synchronized SQLite load, streamed workloads and the actual mix. Capture host pressure, swap, guest CPU and memory, queue delay and grade p95. A failed gate suppresses comparative speed claims while retaining valid grades.
- Support forced serial and fixed-width runs in addition to the predeclared mixed schedule. Repeat the same journeys at C1 and the candidate width before attributing an effect to concurrency. Measure same-width repeats, paired wins and losses and sensitivity to omitting a seed or task. Use independent sessions as units. For each width report audited deliveries divided by that endpoint’s elapsed block time, including queue drain and validation. Show the common campaign clock with barriers separately. Keep first-pass and post-recovery rates distinct. Add two seeds when the preferred deployment changes under that check.
- Compare wall and monotonic clocks, detect host suspension and retain the affected interval. Exclude interrupted blocks from speed comparisons on both sides. Use separately identified replacements for answer coverage under the [0.2 retry rules](../pilot/README.md#retry-rate-limited-coding-requests). Include rejected and interrupted calls in availability and cost accounting. Never splice sparse reissues into original throughput.

## 7. Build, verify and release in stages

Keep the Go entry point. Extend the existing controller and isolated worker with versioned profiles. A first proposal for the record hierarchy is campaign → deployment → task or journey → session seed and width → turn → attempt → grade. Preserve a distinct parent link for revisions, transport reissues and policy branches.

- A manifest pins the build, worker, deployment, task and audit identities, public feedback policy, templates, tools, seed schedule, budgets, rotation and comparison cohort. A turn binds the before and after tree digests, transcript digest, action receipts, timings, usage and verdict per requirement. A retry or revision never creates an extra independent trial.
- Keep source, logs, prompts, diffs, transcripts and failure examples private. Export reviewed counts, digests, missingness, timings and cost coverage through a versioned allowlist. Add schema fixtures in the results repository, link model and engine observations to the run, and keep hosted and local comparisons separate. No automatic promotion.
- Write a durable checkpoint after each accepted action and grade. Resume only from a verified checkpoint into a linked continuation with a new timing segment. Never resend an ambiguous paid call automatically. Report partial evidence offline. Verify hashes before selective regrading and retain both projections.
- Ordinary tests stay offline. Use simulated streams, synthetic guest fixtures and temporary history. Pilot with blind model submissions and approved hosted routes only after offline checks. Predeclare a spending cap and stop on authorization or funding failures. Final confirmation requires operator-managed hardware, unchanged recipes and fresh seeds.

| Implementation PR | Deliverable | Review evidence required before the next stage |
|---|---|---|
| 1 · Baseline and budget | Coverage inventory, current hard-panel results, cost and timing forecast | Reproduce 0.2 counts offline, distinguish missing data, compare forecast to observed work |
| 2 · Recovery | Cohort builder, feedback sanitizer and policy comparison | No holdout leakage, no duplicated parents, matched controls and a prospective test plan |
| 3 · Scheduler journey | Script versioning, edit transactions, state snapshots and cumulative oracle | Golden traces for clean success, regression, recovery, invalid edit, interruption and context exhaustion |
| 4 · Broader workload | Maintenance and SQLite journeys, hard-task scorecards and optional profiler | Valid alternatives, independent oracles, targeted defects and timing noise controls |
| 5 · Scheduling and reports | Budgeted profiles, paired sessions, projections and offline replay | Simulated dual C4, deliberately injected host pause, one-sided slowdown and missing counters all classified correctly |
| 6 · Agent pilot | Bounded tools in a separately selectable mode | Independent isolation review, negative path and resource tests, matched guided comparison |

**Release decision.** Review the first five stages together. Require reproducible offline grades, no unexplained score changes, a screen within 30 minutes and a measured three-to-six-hour decision run on each target with coverage and setup time disclosed. A shorter complete run also meets the latency goal. Repeat timing qualification on the actual mix before ranking machines. If a target misses a budget, publish the miss and revise the workload in a new protocol version. Keep experimental agents optional. Retain the 0.2 tag, results and explicit baseline selections throughout.
