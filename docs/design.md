# Design and decision tree

## Repository boundary

`maxbrrr` contains the evaluator, fixtures, profiles and methods. [maxbrrr-results](https://github.com/zytek/maxbrrr-results) stores reviewed measurements, reports, catalog snapshots, tested recipes, insights and deliberate baseline references. The CLI keeps one [data root](operations.md#using-a-separate-data-checkout) per invocation. Both repositories exclude local workspaces, credentials, replay inputs, private galleries and traces.

Use fresh runs for this series. The repository tasks verify the 90 original files in the pinned Git snapshot before adapting package names for the sandbox. Fixture fingerprints include the grader source and, for hard tasks, the lock. Keep historical IDs and grades out of the new baseline set.

## Evidence and hosted references

Keep version 1 Run and Attempt records immutable. The [archive contract](https://github.com/zytek/maxbrrr-results/blob/main/docs/archive.md) separates sourced claims about models, engines and endpoints from operator descriptions of tested recipes and analyses with digest-bound citations. Insights can be superseded. Only deliberate baseline selection changes the reference. An offline reader can join these records without access to the private replay data.

[OpenRouter](openrouter.md) adds a hosted reference for public tasks. The openrouter-v1 adapter preserves fixture identity and hashes the actual transmitted body. Native Pi timing and isolation remain unchanged. Provider claims, reported usage and measured outcomes have distinct fields. Keep hosted observations separate from controlled local timings.

## Scope supplied by the user

One DGX Spark, multiple inference engines, Pi as the real coding harness. Compare tokens per second and wall time, track regressions over time, and check whether speed changes preserve useful capability and reliable operation. Prioritize one session and two to four concurrent sessions. Keep eight optional. Prefer a 256K serving ceiling and inexpensive recurring tests. Include both authors' benchmarks and our own tasks. Design comes before implementation.

## User workflow

1. **Identify the candidate.** Record engine build, weight revisions, runtime options, Pi profile and hardware state. Name the exact change being tested.
2. **Choose a question.** A parameter change calls for a short performance check. A new quantization calls for paired quality checks. A possible daily driver needs live Pi runs and a concurrency check.
3. **Run a fixed set of cases.** Separate warmup and cold-start timing. Use the same task inputs, limits, harness version and judging rules on each side. Save failures even if a run is interrupted.
4. **Compare against a named reference.** Show matched cases, changed settings, newly broken tasks, fixes, time deltas and uncertainty. Drill down to the actual tool sequence when an agent got stuck.
5. **Decide.** Keep separate recommendations for interactive work and parallel throughput. A fast run never replaces an accepted baseline automatically.

Example question for the first iteration — can a faster profile keep the same review findings and repair success while cutting end-to-end time? A raw serving run can explain a change, but cannot settle that question by itself.

## Round 1 decisions

All six decisions were accepted on 23 December 2026.

| ID | Choice | Agreed direction | What it decides next |
|---|---|---|---|
| Q1 | What wins? | Require preserved correctness and reliability, then prefer lower single-session time. For C2/C4 apply the separate interactive and unattended rankings agreed in Q38. | Failure policy, tie breakers, comparison thresholds |
| Q2 | What is quick? | Per warm profile, target 2–3 min for speed, 5–10 for quality, 20–30 for agent, 30–45 for parallel and 1–2 hours for extended. | Item counts, repetitions, token and time caps |
| Q3 | Where do tasks come from? | Mix deterministic fixtures, selected real project tasks and lightweight open-source subsets. Private material stays local. | Languages, project selection, test oracles, licensing and privacy |
| Q4 | What should Pi reproduce? | Use a frozen controlled profile for regression history and a separate personal profile to validate everyday use. | Tools, instructions, extensions, sampling, context and sandbox |
| Q5 | Who owns the server? | Connect to an existing local endpoint in v1. Keep future lifecycle automation separate. | Launch adapters, GPU coordination, config discovery and warmup |
| Q6 | What should Git remember? | Version compact sanitized JSON, Markdown reports and baseline references in Git. Ignore raw traces, diffs and large telemetry. No database initially. | Retention, replay, redaction and storage layout |

## Round 2 decisions

| ID | Agreed direction |
|---|---|
| Q7 | Cover Python, Go, TypeScript and Bash. |
| Q8 | Score review, investigation and repair independently. Include clean changes to expose false positives. |
| Q9 | Use deterministic checks by default. Allow an optional Codex judge. |
| Q10 | Controlled Pi exposes its four default tools — read, bash, edit and write. |
| Q11 | Use off, medium and high reasoning profiles. Allow documented overrides when a model card recommends or discourages a level. |
| Q12 | Target 262,144 tokens wherever supported. Vary active context, test earlier compaction and compare capacity against 131,072. |
| Q13 | Test independent agents and an interactive foreground session under background load. Prioritize foreground responsiveness. |
| Q14 | Apply the [initial regression thresholds](history.md#regression-thresholds) and calibrate them against repeatability. Require explicit baseline promotion. |
| Q15 | Keep controlled single-change comparisons and best-available deployment comparisons separate. |

## Round 3 decisions

| ID | Agreed direction |
|---|---|
| Q16 | Standalone Python CLI managed by uv. Keep the core light and optional benchmark dependencies separate. No GPU runtime required on the evaluator side. |
| Q17 | Start with [16 original cases](workloads.md#initial-task-collection), four per language. Use smaller frozen subsets for routine checks. |
| Q18 | Support tasks made from real bugs in the format from day one. Automate capture later. Keep private cases separate. |
| Q19 | Optional Codex judging uses a versioned rubric and hides engine identity. Deterministic failures stand. Require explicit permission before sending private code. |
| Q20 | Isolate agent commands and generated code with Bubblewrap. Keep inference transport and hidden verification outside the agent workspace. |
| Q21 | Test new prefixes, reused prefixes, growing conversations and sessions resumed after competing work. Check correctness at each stage. |
| Q22 | Report reasoning, generation and tool efficiency alongside elapsed time. No independent penalty for verbosity. |
| Q23 | One initial attempt per selected task. On a new failure, allow two extra attempts per side when available and within budget. Preserve every attempt. |
| Q24 | Reusable engine profiles describe the intended setup. Keep observed values and verification gaps alongside them. |
| Q25 | Terminal, JSON and Markdown first. Support a later offline HTML viewer from stored results. |

## Round 4 decisions

| ID | Agreed direction |
|---|---|
| Q26 | Use the [CLI workflow](implementation.md#command-line-workflow) with saved profiles or an explicit URL and model. |
| Q27 | Use a fixed [speed protocol](workloads.md#speed-protocol) with thinking off. Run the 64K–240K sweep separately. |
| Q28 | Support recommended, greedy and custom sampling. Preserve model-card revisions and effective overrides. |
| Q29 | Require every mandatory check to pass. Show individual requirements alongside the verdict. |
| Q30 | Distinguish verified, declared and unknown settings. Block trusted promotion on critical gaps or conflicts. |
| Q31 | Keep [independent references](history.md#baseline-selection) by workload and by engine. |
| Q32 | Retain failed workspaces locally. Save sanitized results and local patches before removing successful workspaces. Provide explicit cleanup by age and size. |
| Q33 | Measure unnecessary exploration on an extended task with distractions. |
| Q34 | Deliver [six milestones](implementation.md#milestones), starting with raw speed and offline comparison, then isolated Pi tasks. |

## Design review decisions

Q35 asked for confirmation after the initial design walkthrough at `65b1c07`. The user requested an independent GPT-6.3 Astra review at xhigh reasoning effort before implementation and accepted the following revisions. At this stage approval covered the design only.

| ID | Agreed direction |
|---|---|
| Q36 | Adopt all five review findings. Control [cache state](workloads.md#cache-scenarios) across runs, define [measurement eligibility](history.md#measurement-eligibility), separate screening from confirmation, specify the [concurrency schedule](workloads.md#concurrency-scenarios) and test session correctness early. |
| Q37 | Add sanitized recorded fixtures for all three engines, [stability checks](workloads.md#stability), cost per successful task and [measurement confidence](history.md#confidence-and-confirmation). |
| Q38 | After correctness and reliability checks, prioritize foreground responsiveness for interactive C2/C4. Rank unattended work separately by validated tasks per hour. |
| Q39 | Adopt the [revised milestones](implementation.md#milestones). Establish one representative Pi repair before expanding the task set. Keep optional judging, automatic capture, upstream integrations and HTML later. |

## Round 6 decisions

Following the second Astra review and SparkBench comparison, the user accepted Q40–Q43 and Q45–Q46 and declined Q44.

| ID | Decision |
|---|---|
| Q40 | Rank absolute [foreground latency under load](workloads.md#concurrency-scenarios). Tighten [promotion rules](history.md#baseline-selection) and [decode eligibility](history.md#measurement-eligibility). |
| Q41 | Add an independently runnable [agent-probe](workloads.md#agent-probe) in M2. |
| Q42 | Add a [context-curve](workloads.md#context-curve) in M4 using the same operation at seven active context sizes. |
| Q43 | Use the curve and paired Pi compaction trials to recommend earlier compaction per configuration. |
| Q44 | **Declined.** Keep [SparkBench](upstream.md#sparkbench) as a methodology reference only. Exclude v2 and PBM integrations from the roadmap. |
| Q45 | Never silently change the workload after failure. Record [fallbacks](history.md#fallbacks) as separate cases. |
| Q46 | Keep the six milestones in order and the ten measured M1 requests unchanged. The hold applied until the later implementation request. |

## Implementation authorization

The user subsequently authorized M1 and M2 and allowed M3 work during the wait for the separate vLLM upgrade. The upgrade finished before the [live smoke test](concurrency.md#live-validation-on-23-december-2026). The [operator guide](operations.md) describes the current CLI. Later milestones remain design targets.

## Boundaries

A shared record connects streaming requests, Pi tasks and later upstream imports. Independent checks evaluate task outcomes. Comparisons consume saved evidence offline. Engine installation, lifecycle management, upgrades and model downloads stay outside the evaluator. The [worked example](implementation.md#worked-example) illustrates how evidence changes the decision.

## December diagnostic layer

The user approved the [M3.5 diagnostics](diagnostics.md) after reviewing the December tests. Use frozen one-turn tasks to separate generation, extraction and execution failures from Pi behavior. Keep the four original repairs and seven coding requests stable. Track extra repairs and equivalent variants by family. Report time and tokens per success including failed work, isolation failures, effective effort evidence and memory pressure. Keep the imported protocol, corrected results and new live measurements distinct. The single-turn context curve precedes the planned Pi compaction and concurrency work.

## Repeated coding comparisons

Treat each complete suite as one observation of everyday behavior. Sample variation across launches and across requests within a launch. Use the [repeat methodology](history.md#repeat-methodology) for quick checks, routine paired runs and targeted follow-up. A fixed seed is useful for debugging. Daily use is better represented by a distribution of successes and costs.

Store planned order, configuration, workload revision, repeat number, requested seed or explicit unseeded mode, launch identity where known, and actual run IDs. Keep evidence of transmission and effective settings separate. Planning and reporting belong to maxbrrr. Operators retain control of the servers. The evaluator must never restart an engine to satisfy a plan.

## Campaign and evidence reporting v1

[Campaigns](repeats.md#durable-campaigns) bind two explicit pilot record digests to an alternating schedule, requested seeds, planned denominator, strict pass-rate criterion and precision target. Append-only local entries link each slot to an immutable result digest. Separate retry entries preserve the original comparison. Endpoint metadata checks are opt-in and outside measurement. Campaigns never select a baseline or control a server.

[Paired uncertainty and failure evidence](repeats.md#interpreting-reliability-v1) are offline projections. A task is the bootstrap sampling unit. A repeat is the unit for observed run variation. Recorded failures remain distinct from unresolved evidence. The timing contract, sandbox, grading and baseline eligibility stay unchanged. [Private repair packs](capture.md#private-repair-packs) bind an ordered list of previously verified fixture identities without expanding default workloads.

## Repository v1

The [repository experiment](repository-plan.md) adds two navigation and repair tasks and two feature implementations. Source identity, grading implementation, issue wording and probes are bound to each fixture. This workload preserves directory layout without changing the existing private flat-file capture format. The existing Pi time budget applies to the agent. Independent verification uses a separate copy and separate limits. Only sanitized attempt outcomes and numeric metrics enter shareable summaries.

## Hard repository protocol and shared Mac controller

`repository-hard-v1` is an additional protocol. It alternates six [maxbrrr issues](hard-python.md) with six [GoAWK issues](hard-go.md). The four original repository jobs and their grading rules stay available for replay. Each hard fixture fingerprints the pinned source manifest, issue definitions, graders, test driver and dependency lock. Hard jobs use the same Pi tools and resource boundaries as the original jobs. Python receives selected locked package directories and files through read-only mounts. The project installation, development environment, hidden checks and reference solution stay out of the agent's workspace.

Two independent results determine a strict pass.

1. The implementation must change allowed production files, retain existing tests and pass every control and challenge. The grader copies only production edits onto a fresh tree. It runs each behavioral check in a disposable sandbox and compares bytes and exit status in the parent. Go builds and protected tests run separately. Python checks exercise selected APIs from the pinned snapshot.
2. The agent must add tests. In fresh, isolated copies the same tests must demonstrate a failure on the original code and pass on both the submission and an independent solution. Each run gets only its own code and the submitted tests. No test process receives another tree's output. A test tied to the candidate's internals can fail the reference check even when its implementation is correct.

The Python driver accepts ordinary synchronous pytest assertions during the call phase. It rejects skips, expected failures, collection and setup failures. Go checks named tests in existing packages, including subtests, through the Go JSON stream. A failing test needs an observed run, a failure diagnostic with a Go file and line number and a matching failure event. Panics, skipped tests, build errors and TestMain cannot demonstrate a regression. The test identities must agree across the three trees. Go counts include parent and child test events. These counts serve diagnostics only. A passing test that misses another bug is still possible. Neither language's in-process test framework is an adversarial security boundary. Independent behavior checks remain mandatory.

Each attempt stores separate binary implementation and test-quality scores, with absent evidence left unobserved. Failed submissions remain in the denominator. The test-quality timer is inside validation time, outside Pi time. The 131 challenge and control probes have stable, human-readable descriptions. The [failure view](operations.md#hard-repository-workloads) uses saved check outcomes and public descriptions. It never needs a trace or an external judge. Several failed probes may reflect the same underlying issue.

The [paired controller](paired.md) stages separate jobs for distinct private LAN addresses. It shares a fresh input recipe or a verified existing recipe across both jobs. It qualifies combined guest capacity before launching the two systemd units concurrently. Each retains independent history and recovery. Comparison requires matching recipe digests and seeds. The controller measures overlap of the two timed intervals on the guest. The hosts can complete different amounts of work or start at different times. Shared CPU, network and filesystem activity may affect timings. Shared runs carry a distinct setting, cannot supply standalone baseline evidence and cannot be pooled with solo repeat timings.

## Application and deployment evaluation v1

The application suite separates building a working page from navigating a repository. Each of six product briefs has a one-shot protocol and a Pi protocol. A single isolated browser grader checks both. The workload fingerprint covers the task module, grader, CDP driver and browser package lock. The protocol and output budgets are separate replay inputs. Require every observed contract and a successful browser run for a pass. Keep unresolved grading failures distinct from verified behavior failures. The tests include one deliberately broken implementation per task. They establish sensitivity to selected defects, not broad model discrimination.

[Offline application review](application-tasks.md#offline-review-of-application-v1) preserves the v1 run and checks counter formatting and SVG layering using the saved page in the original sandbox. The v3 review also tests two interpretations of empty routes and graph input order. Each derived report names its review version and implementation digest. Unstable reproductions remain unresolved. Review timings stay separate from inference and original grading.

The live application-v2 grader records strict and revised results in one attempt. Repeated renders run inside the same disposable sandbox boundary and contribute to validation time. An optional local one-shot thinking cap is a separate request field, recorded in settings and the replay contract. Changing either the reasoning allowance or the total completion limit starts a new input series.

The [matrix](matrix.md) compares explicitly selected runs. It checks compatibility across every pair before showing a frontier. The objectives are strict completions and campaign time, with an additional peak memory frontier when observations allow it. Leave estimates out of the memory frontier. The [deployment assessment](deployment.md) binds optional operator evidence to a launch, run interval and result digest. Keep evaluator resources separate from service and serving-host observations. A low cost per success can coexist with pressure or incomplete deployment evidence.

### Client phases v1

A completed direct stream records durations from request dispatch to first payload and between consecutive payload events. For Pi the bridge observes HTTP response blocks before downstream drain, including compactions. Wait sums first-payload delays across requests. Stream measurements can include buffering, previous writes, transport and scheduling. They cannot isolate model compute. The client attributes a positive gap to reasoning, answer or tool-call data only when both events carry that category alone. Other gaps include mixed payloads and transitions. Coalesced events add no measured duration. An absent span remains unknown. Partial streams and incomplete Pi coverage do not provide a complete phase breakdown.

Tool execution uses the union of completed tool intervals. The existing tool duration sum remains available. Recovery measures time from the first recognized failing test's completion to Pi settlement. It can include another test, a model request or both. It does not imply the defect was fixed. Validation runs separately. Do not add overlapping phases, or use these durations to infer tokens per second. The phase version is independent of the existing timing protocol. Older records keep their original boundaries and have no inferred phase data.

The [private gallery](operations.md#review-a-run-privately) reads fixed artifact names. It never loads an application in the reviewing browser. Candidate text is escaped, images are embedded as JPEG and the page disallows scripts and network access. The gallery is a review aid and cannot change a score or adjudication.

## Quality budgets and concurrency

The [staged plan](staged-benchmarks.md) uses `staged-v3` with `quality-v1` across direct and Pi workloads. Historical runs retain their own contracts. Applications use the versioned application-v2 grader. Width, deadline, request count and reply and thinking budgets are part of the frozen replay contract. The queue measures HTTP overlap and elapsed time through grading. Concurrent changes to serving configuration remain outside the evaluator.

The optional [staged-v4 schedule](staged-benchmarks.md#choose-a-scheduling-strategy) assigns widths before dispatch. It keeps case order, fixtures and deadlines fixed. A bounded worker runs one isolated case through grading before drawing another. Independent full, expansion and application cases use this queue. Session turns, dependent journeys and shared-prefix probes keep their original sequence. Keep the width and shared-runner setting in every timing comparison. A loaded pass rate describes reliability under that load. One serial seed alone cannot establish equal reliability across widths.

For each completed attempt, record the old limits and compare direct request time or Pi process wall time before grading. Count forwarded Pi calls, including compactions. Take maxima from the final valid usage of each streamed response. Summing a conversation would overstate per-reply usage. An incomplete maximum can establish an overrun. It cannot establish compliance. The diagnostic flags never change a grade or imply that an earlier cutoff would have reproduced the observed trajectory.

Under `--original`, Pi application output experiments record the effective per-reply limit in pi_output_limit and on each attempt. The optional local thinking_budget_tokens and the effective output cap are part of the frozen contract. The 32K setting applies only to the application suite. Keep the existing Pi timing and request ceiling. See [application tasks](application-tasks.md#pi-application-reply-allowance).

## Research amendments

The archive keeps original catalog claims separate from dated findings. A finding cites one or more exact catalog revisions and canonical run digests. Corrections supersede an earlier entry on the same cards. A local Git commit can anchor historical evidence outside active results. Hosted parent references use the frozen input digest. Neither reference mechanism makes the old run eligible for selection. Use `archive check --verify-archived` to resolve the actual blobs, including the hosted parents.

### Reply validation and reasoning events

New unified runs record `reply_validation=usage-v2`. A reported total above the reply ceiling invalidates the response. A reasoning count above its request records the peak excess and a configuration conflict while preserving the answer and grade. Some engines include forced-close control tokens. Inspect independent evidence before comparing budgets. Missing counters cannot establish enforcement. Record requested Pi thinking allowances by request ordinal so an attested compaction request can be checked against its smaller cap. Retain all earlier histories as recorded.

Hosted runs record `reasoning_stream=text-details-v2`. Validated reasoning text details contribute to payload timing and session leak detection. Duplicate representations in one event count once and inconsistent or unsupported encodings fail validation. Do not mix those timing records with older hosted measurements.

### Matched concurrency diagnostics

`width-study-v1` is a selected panel of eight existing graded fixtures. Within a seed, both widths have identical task order, sampling and allowances. The controller supplies the same private trial entropy to every repetition. C2 dispatches consecutive pairs and waits for both tasks before releasing the next pair. This barrier controls peer assignment. Its wall time is unsuitable for projecting a work-conserving queue. Record tail periods and actual overlap separately. C1 reuses the same task and timing path. These records are excluded from full-suite coverage.

For this panel the Pi bridge stores the first and last outbound body (each at most 512 KiB) and a hash per request in the private job directory. This happens after process timing, outside the tool workspace. A large body is omitted and its digest remains. No headers are stored. No ordinary suite opts in. The independent `peer-probe-v1` replay client parses responses without executing any generated tools. It reports client-side concurrency and Unicode character differences, with no inference about server slot membership.

For vLLM the trusted bridge translates the canonical thinking allowance to `thinking_token_budget` after applying shorter compaction limits. The same translation is applied to direct requests. Check effective behavior independently before comparing deployments.

### Three-width confirmation

The [width panels](width-panels.md) extend the fixed-group experiment through separate `width-panel-v1` and `width-holdout-v1` protocols. They reuse the existing isolation, quality limits, replay contract, per-attempt scoring and client timing. The new confirmation fixtures are disjoint from the initial panel. Only panel workloads may carry matched private entropy between widths. A missing grade cannot erase a sibling grade. Matched throughput and retrospective validator retry estimates use narrower, explicitly recorded sets. No schedule automatically adopts a faster setting.

The C1/C2 repository and application width panels exercise the same grading and isolation paths as their named workloads. They keep separate protocol identifiers, require the pinned archive or browser, and never enter baseline selection. See [the panel procedure](width-panels.md).

The width report also records `queue-cost-v1` for the [cost of all selected queues](width-panels.md#budget-for-every-collected-queue). This offline calculation preserves measured time spent on unresolved grades while leaving the timing eligibility, individual verdicts and protocol versions unchanged.

## Crown reasoning evidence

The [spark.cu Crown profile](spark-cu-crown.md) separates effort, Tekken
prompt mapping and the Think-Guard limit. The `spark-cu` engine translates
the canonical quality-v1 allowance to `thinking_budget` on direct and Pi
requests after any Pi compaction adjustment. Hash the transmitted request
and retain the canonical limit in settings. The adapter changes the request
contract for this engine only. Preserve generic-engine histories separately.

### Pi relay shutdown

The isolated HTTP relay runs on a daemon thread. A response write can fail while
the interpreter is exiting. The standard server error handler writes a traceback
to buffered stderr and can abort the process during shutdown. The relay records
the exception type with one direct write to the private diagnostic pipe. This
changes error logging only. The client must still receive a complete stream and
finish, Pi must exit successfully and the grader must validate the task. Keep
prior process failures in history and record any replay under its own revision.

### Substitution review v2

The frozen repository-hard-v1 fixture distinguishes ordinary field writes on a miss,
but the reference can still rewrite the record when the target is NF. This affects
submitted regression tests. The offline review reports the original grade, a
`reference_only` grade with the repaired reference and unchanged candidate gates,
and a separate `reviewed` grade requiring correct NF behavior for both sub and gsub
on a match and a miss. New probes check the substitution count, field count and
exact record bytes. The two derived grades have different meanings. Keep them out
of the v1 baseline and preserve the original time. An ungraded attempt receives
neither derived grade. Apply this review to an entire comparison group before
drawing conclusions about effort or concurrency.

### Repository hard grader v2

The suite and queue protocol stays `repository-hard-v1`. Its new
`settings.grader` is `repository-hard-v2`. Fixture hashes cover the new
wording, controls, test reader and independent solution. Reports still recognize
the old grader. Matching, diagnostic retries and the current quality plan must
keep the grader versions separate. Use the original evaluator revision to replay
old fixtures. The offline reviews above are sensitivity checks of old prompts.
They do not recreate an attempt under the new instructions.

The v2 Go reference skips assignment to the special NF target when a substitution
returns zero. Both operations have positive and negative checks. Further controls
exercise successful same-value writes and repeated misses. Field splitting now
specifies the upstream empty-separator exception. Python occupancy requires the
peer count at dispatch even when there is no useful event. All submissions must
run the same test identities on all three trees. Diagnostic counts distinguish
mixed assertions and errors in Python and subtests missing below a failed Go
parent. Neither observation overrides a strict failure. Only counts leave the
private grader.
