# Choosing and maintaining a local coding setup

For current usage see the [benchmark workflow](benchmark-workflow.md). The original and expansion suites are separate so historical comparisons retain the original task mix. The research record is checked before a scored guest job. Launch details remain operator evidence until independently corroborated.

Implementation plan · 26 December 2026 · Starting revision `26837af`

**The decision we need to make** is which combination of model, weights, server, machine, settings and Pi harness to use for a particular kind of coding work. After an update we need to know what got faster, which abilities changed and what became less dependable. The unit of success is a user's job. A working fix, a fully compliant submission and an agent process that exits normally are three different observations.

This is a proposal. Commands and data structures marked **proposed** describe work to build. Existing reports, fixtures and baseline rules continue to apply. Keep the evaluator focused on observable agent behavior and service performance. Leave perplexity, logits, kernel parity, speculation proofs and numerical fidelity to the engines. Record engine options as possible explanatory variables.

**Reading guide** — start with the [delivery order](#8-implementation-order-and-definition-of-done) for the next development session. The first useful change is an offline report against existing results. No new GPU campaign is needed to validate it.

| Goal | Design |
|---|---|
| Choose a setup for a job | [Decision report](#1-start-with-the-decision-report) · [Grading](#2-explain-the-grades-already-recorded) |
| Keep comparisons meaningful | [Model and engine review](#3-investigate-the-model-and-engine-before-measuring) · [Replaying inputs](#4-replay-a-particular-run-after-an-update) |
| Evaluate Pi extensions and fine-tunes | [Controlled LoRA and harness experiments](pi-experiment-plan.md) · [Reliability research](pi-reliability-2026-12-26.md) |
| Test realistic coding work | [New cases, persistent changes and operational tests](#5-add-tasks-that-distinguish-plausible-daily-drivers) |
| Establish and maintain references | [Mac and two inference hosts](#6-run-from-this-mac-against-two-inference-hosts) · [Upgrade workflow](#7-upgrade-and-baseline-workflow) |

## 1. Start with the decision report

Show one row per setup **per workload**. Lead with counts, wall time and losses against the chosen reference. Allow drill-down to attempt, failed requirement and evidence source. A default page should answer these questions in order.

| Question | Primary measures | Detail that changes the decision |
|---|---|---|
| Can I trust the work? | Strict first-attempt passes over planned jobs, functional repairs, defects missed and false alarms on clean code | Which hard requirements broke, unsupported findings, scope violations, previously working behavior lost |
| How long will I wait? | Time to first useful tool, time to agent finish, time through independent validation, successful jobs per elapsed hour | Compare matched successes and all-job cost separately. Show tool, prefill, generation and grading evidence where available |
| Will it behave consistently? | Always, sometimes and never solved per distinct task, completion by deadline, infrastructure incidents, retries, loops and isolation failures | Include affected jobs and distinct incidents. Show observed sample sizes and unresolved jobs |
| What changed after the upgrade? | Both passed, lost, gained, neither passed or unresolved by task and repeat | List configuration differences, compatible comparisons, missing evidence and next diagnostic |
| Where should I use it? | Separate recommendations for interactive edits, review, sustained repository work and unattended queues | Require the relevant capability and reliability checks before ranking speed. Explain a tie or an undecided result |

**Proposed decision policies**

- **Interactive C1 and foreground under C2/C4 load.** Preserve strict and functional outcomes, avoid new critical failures, then prefer lower elapsed time to verified completion. Report foreground delay under load separately. First visible prose does not count as a useful tool action.
- **Review and investigation.** Prioritize missed consequential defects and unsupported claims. Show detection, localization, evidence and reporting separately. Never let a high clean-case count hide missed bugs. Use time as a tie-breaker.
- **Long repository work.** Require earlier acceptance tests to remain green, state and instruction continuity after resume, no cross-session disclosure and acceptable completion within the declared deadline. Report time to finish the whole change.
- **Unattended work.** Rank strict successes per queue wall hour under verified concurrency, subject to declared quality and reliability requirements. Include time spent failing. Show startup separately and optionally amortize it for short batches.

Keep both an engine-specific upgrade baseline and a preferred setup per use case. Choose acceptable losses, critical cases, deadlines and any cost assumptions before seeing candidate results. Avoid a single weighted leaderboard. Where speed and capability trade off, show both options and which detected-error cost would flip the choice. Never assume a silent review miss will be detected.

## 2. Explain the grades already recorded

The [December report](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-gb10.html) and [fixture breakdown](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-day-results-2026-12-25.md#where-the-single-agent-difference-came-from) are useful acceptance examples. The deeper audit used the original five single-agent runs per setup and private evidence on the Spark. The public CSV alone cannot reproduce every check.

| Infernix setup | Strict / 80 | After correcting only unambiguous line numbers | If also crediting functional Go fixes missing only a valid regression test |
|---|---:|---:|---:|
| Qwen4 low | 55 | 61 | 66 |
| Flash Next medium | 65 | 68 | 72 |
| Flash Next low | 74 | 74 | 75 |

The last two columns are **post hoc sensitivity checks**. They illustrate how the definition of success affects the gap. A wrong citation or missing regression test still violates the original request. Never publish 66 as Qwen4's strict score. Qwen4 also got cause, trigger and expected result right in 20/20 investigation attempts, actual result in 17/20, and all requirements in 11/20. Show those facts together.

### 2.1 Preserve evidence before changing any grader

1. Add an offline importer for selected saved runs. Start with the 15 original Infernix `full-v1` runs in the [Pi ledger](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-pi.csv), tags `inqdayal`, `inqdaybl`, `inf256bm`, `inf256bl`, `inf256daym`, `inf256dayl`. Filter on original variant and requested seeds 101/202/303/404/505. Match run IDs to the private `.local/night1/results/` on the Spark. Keep the cache-size changes visible. Verify counts, fixture revisions, IDs and hashes before importing. Do not equate profiles that changed between launches.
2. Keep the primary record immutable. Derive a versioned breakdown from `Attempt.checks`, metrics, status, error and flags. No answer text is needed for most fields. Produce the report even if the private archive has expired. Label unavailable reasons as unknown. Use anonymous test records in Git.
3. For optional regrading, verify the recorded answer or patch hash and matching pristine fixture first. Transfer only the required private evidence to a restricted local store. Regrade static answers offline. Run any generated code only through the existing isolated verifier. Save a separate assessment with source ID, attempt key, source digest, grader version and reason. Never alter original times or scores.
4. Add a read-only citation diagnostic. Require valid original schema, allowed file, in-scope work and a unique exact stripped source line for each quote. Correct only its line number in memory and rerun the original grader. Distinguish repeated text, missing text, wrong file, and a remaining semantic failure. No fuzzy fixes. A separate prompt variant can test numbered source or ask Pi to validate its own citations.

**Acceptance** — reproduce the strict totals and per-field investigation results. With the verified private answers, reproduce the six, three and zero citation recoveries. A missing file, changed fixture or ambiguous quote must never earn credit. With only public evidence, explain exactly which checks cannot be reconstructed.

### 2.2 Introduce a versioned requirement breakdown

Keep v1's all-required-checks rule and existing status vocabulary. Add a typed assessment for each attempt, referencing a versioned definition per fixture. Each requirement has a stable ID, category, whether required, applicability, result, reason and evidence origin. Use `pass`, `fail`, `unknown`, `blocked` and `not_applicable`. Separate observed failures from checks the harness could not execute. A required unknown blocks a strict pass.

| Family | Report independently | Failure example to retain |
|---|---|---|
| Repair | Allowed edits, builds, existing behavior, each hidden functional requirement, submitted regression on fixed and original code | Working patch, regression passes on both versions |
| Defect review | Parse and schema, verdict, seeded defects found/missed, extra claims, duplicate claims, reproduction, location, quotation | Right defect, wrong line, plus one unresolved extra claim |
| Clean review | Correct clean verdict, unsupported findings, pending novel findings, scope | A plausible false alarm has different cost from malformed JSON |
| Investigation | Cause, trigger, expected and actual output, ordered trace, source attribution and evidence | Correct mechanism but wrong output or inaccurate trace |
| Tool interaction | Valid request shape, exact arguments and values, observable side effect, recovery, isolation, stop condition | Valid edit wrapper with one dropped character |
| Persistent work | New functionality, preserved earlier behavior, scope per stage, instructions followed, recovery after interruption | Final code passes latest request but breaks an earlier requirement |

- Map by check name and fixture version. A functional repair requires all applicable independent behavior and existing-test checks. Report scope and regression obligations alongside it. If scope prevented safe execution, functionality is unknown. A passing self-written suite alone earns no behavioral credit.
- For reviews, keep the current strict witness match and counts. Add a diagnostic match to a known probe's expected and actual behavior independent of line accuracy. Deduplicate by seeded defect. Count false positives on clean cases separately. Invalid JSON has a failed format check and unknown semantic content unless separately adjudicated. Do not infer false semantic answers from v1's cascade of false checks.
- For Go, split the existing red/green boolean into missing, build error, fixed version failed, original passed, correct failing assertion, panic, timeout or inconclusive. Keep the two-second assertion requirement. Store verifier-controlled reason codes and retain the original strict boolean. A verifier timeout is distinct from a submitted test timing out.
- Isolate candidate errors from harness failures. Distinguish wrong output, disallowed edits, model output limit, agent timeout, tool sandbox OOM, missing toolchain, endpoint loss, guard shutdown and interrupted runner. Preserve uncertainty when cause cannot be established. Correlate a service outage with affected attempts using an incident ID.
- Add a blinded local adjudication queue for new findings. Record verdict, reason, reviewer alias, rubric revision, evidence hash and superseded decision. Count unresolved findings explicitly. Keep the existing [optional judge](judge.md) advisory and separately authorized. Show original and adjudicated views. Never silently turn pending into clean or incorrect.
- Report strict passes / planned jobs, evaluable jobs / planned jobs, and each component's passes / known applicable jobs with blocked and unknown counts. Show first attempt and eventual recovery separately. Never sum partial credits into a new universal intelligence score.

**Implementation** — begin with a pure report projection alongside [analysis_tasks.py](../src/spark_eval/analysis_tasks.py), [tasks.py](../src/spark_eval/tasks.py) and [history.py](../src/spark_eval/history.py). Reuse it in repeats, Markdown, HTML and CSV. Add a v2 verifier envelope only when the new result cannot be inferred. Today's [verifier boundary](../src/spark_eval/tasks.py#L154) accepts a precise set of booleans. Explicitly dispatch v1/v2, reject undeclared keys, contradictory status and arbitrary text. Preserve redaction for captured private fixtures. Test with synthetic wrong-line, duplicate, malformed, correct-plus-extra, timeout, scope and missing-evidence cases.

## 3. Investigate the model and engine before measuring

Make a reviewed model/engine record a prerequisite for **every scored benchmark**, including speed, repeats, rechecks and replay. Permit offline planning, history, inspection and clearly labeled unscored discovery probes without it. Keep network research out of ordinary tests and the timed path. A new combination starts with the model publisher's card, the actual quant publisher's notes, the engine build's template, recipe, relevant source and release notes.

### 3.1 Record what we expect

Add a versioned record under `research/` for each materially different model, artifact, engine and template combination. Profiles reference its ID and digest. Keep local SSH aliases, paths and credentials in ignored deployment files. Reuse shared model notes across hosts. Require fresh deployment evidence on each host.

| Evidence | What the investigator records |
|---|---|
| Provenance | Upstream links pinned to revisions, date checked, reviewed build range, base and converted artifact identity including sidecars and drafter, tokenizer and template hashes, unresolved questions |
| Mode mapping | Per API and tool mode, omitted/default vs off, supported labels, aliases, inserted instructions, preserved reasoning across turns, conflicting flags, special tokens, response parser |
| Sampling | Card recommendations by mode, engine defaults and request precedence, temperature, top-p/k, min-p, penalties including DRY, seed support and limits |
| Budgets and stops | Native and advertised context, per-request limit and shared pool, Pi cap, thinking cap, answer reserve, request count, loop intervention, compaction, cancellation, timeout |
| Runtime | Weight/activation/KV formats where known, speculation, tool-call repair, prefix policy, batching limitations, residency and storage, observable counters and documented pitfalls |
| Benchmark policy | Which distinct modes to test, recommended production recipe, controlled comparison settings, unsupported probes, expected trade-offs and critical unknowns |

For each field retain source and status. Separate documented, configured, sent and observed values. A successful response proves acceptance at most. A server log can corroborate an applied budget. Unknown is different from disabled. If the artifact, build, template or relevant defaults drift, show the diff and require the affected research to be refreshed before scoring. A routine OS update with unchanged model behavior needs a new machine snapshot and preflight, without repeating unrelated card research.

### 3.2 Validate the actual launch

Run a short unscored preflight in a separate namespace or before a documented cache reset. Check endpoint identity, runtime settings and context, a direct reply, a tool call with an exact identifier, follow-up using its result and a short reasoning task for each proposed mode. Check streaming completion, usage accounting and an off request when supported. Look for an alias, ignored field, rejected combination, truncated reply or server-injected control. Prefer structured engine evidence. Correlate logs by request ID where possible. If only time windows exist, label the counters aggregate and reject ambiguous attribution.

**Decision rules** — absent or stale review blocks scored dispatch before the first benchmark request. A contradiction blocks the affected comparison. A documented observability gap allows a reviewed exploratory run with an explicit limitation, never a trusted claim about that setting. Do not silently substitute a mode or fallback. Reuse a still-valid review across repeated runs. Refresh launch evidence after a restart. Store the attestation with the measured run.

### 3.3 Compare actual work, not the label

The [Flash Next template](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/tools/chat_templates/qwen3_8.jinja#L52-L78) adds a brevity instruction for low, leaves medium unmarked and maps high to xhigh. The [Qwen4 template](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/tools/chat_templates/qwen4_35b-a3b.jinja) maps medium to high. Check each build and API. [Qwen's card](https://huggingface.co/Qwen/Qwen3.8-Flash-Next) warns about multi-turn latency.

In December all 741 Flash Next low/medium requests had a 12,288 thinking allowance and 16,384 output cap. Low recorded more Pi reasoning tokens on 76/80 task-repeat pairs, 199,167 vs 82,103 tokens, 381 vs 262 tools and 9 vs 0 loop interventions. Two tasks accounted for eight of nine net extra strict passes. Use this as a reporting test. Never assume effort labels define an ordinal scale across models.

- Resolve settings once across standalone, Pi, sessions, queues and diagnostics. Preserve both requested and mapped levels. Deduplicate verified aliases in sweeps. Make omitted, disabled and explicitly selected modes distinct. Reject unsupported Pi modes before dispatch.
- Compare a **controlled** arm with one changed option and a **recommended deployment** arm using each card's recommended recipe. Label all changed dimensions. A separate equal-deadline or equal-token-budget sweep tests utility under constraints. Avoid enforcing equal answer length on open-ended jobs.
- Report reasoning tokens when observable, output including reasoning, reasoning before the first tool, turns, retries, interventions, stops, tool time, total time and success by task. No double counting. Keep server counters separate from Pi counters and display coverage. Split a fixed-history first reply probe from an adaptive complete job to localize where extra work appears.

**Implementation** — extend [config.py](../src/spark_eval/config.py), [cli.py](../src/spark_eval/cli.py), [single.py](../src/spark_eval/single.py) and [pi.py](../src/spark_eval/pi.py). Add a shared resolver and explicit Infernix, VeloEngine and ds4 capability records. Current profiles support a limited engine enum and standalone mapping is independent of Pi. Use the existing generic transport when appropriate. Keep the review and preflight checks independent of transport. Test aliases, missing evidence, stale notes, unsupported flags, an ignored seed, zero vs absent reasoning and a fresh launch with changed limits.

## 4. Replay a particular run after an update

**Guarantee the benchmark inputs we control.** The same initial conversation, file bytes, tools, task order, random challenge values, budgets and cache protocol should be recoverable. A model seed is a separate request. It cannot guarantee the same responses, scheduling, timestamps, tool outputs or follow-up messages.

### 4.1 Three modes

| Mode | Behavior | Use |
|---|---|---|
| Fresh | Generate new inputs and save a private immutable manifest before warmup | Everyday exploration, new baseline series, generalization checks |
| Paired | Generate once per repeat, reuse on both arms and keep different repeats distinct | Controlled A/B, comparing two hosts, effort sweep |
| Replay | Read a saved manifest or the original run's manifest reference, verify it, and create a linked new run | Upgrade checks, forensic reruns, reproducible bug reports |

Support a separate scripted request replay for diagnosing one turn. Reconstruct only verified, approved input messages and tool schemas. Never execute recorded tool calls to manufacture a successful live-agent score. Label static replay separately. Keep fresh unpredictable isolation probes in the campaign even when repeating a known challenge.

### 4.2 What goes in the manifest

- **Private input bundle** under `.local/replay/` with restricted access. Store schema and generator versions, unique bundle ID, ordered repeat and attempt keys, exact variable inputs, initial prompt bytes or lossless construction recipe, initial workspace and fixture references by digest, generated files, challenge values, padding, prefix sharing and warmup plan. Store fixed queue order, logical session identities, dependency edges and planned release events. Preallocate inputs before asynchronous workers start. Never derive them from completion order.
- **Frozen measurement contract** with grader, requirements and timing versions, evaluation revision and dirty state, Pi and toolchain versions, system prompt and tool schema fingerprints, sampling and per-turn seed policy, caps, client count, timeout, warmup and cache policy. Separate workload data from deployment changes. A rerun may change the model or endpoint deliberately without regenerating the task.
- **Portable result** with opaque bundle reference, digest of the manifest, case and repeat keys, input equivalence status, request hashes, source run and comparison scope. Keep actual random values, private paths, full messages, patches, logs, credentials and low-entropy challenge hashes out of Git. Preserve a restricted copy of every selected baseline bundle independent of ordinary trace cleanup. Provide a dry-run inventory and restore check.
- **Per-request evidence** with distinct hashes for controlled initial input, actual serialized request body and subsequent turns. Ignore transport headers and secrets. Keep a second comparison of task content excluding only named deployment fields. Detect injected dates, cwd, dynamic tool definitions and Pi metadata. Freeze them where supported. Otherwise show a request diff classification and downgrade the equivalence claim. A new endpoint URL alone should not perturb the task.

Existing v1 `request_hash` for Pi summarizes a sequence of requests. It cannot regenerate messages. Preserve that meaning. Distinguish exact initial request, matched task with declared request changes, and unmatched input. Report subsequent divergence as an observation. Do not require the entire transcript to match before comparing two live agents.

### 4.3 Remove uncontrolled benchmark randomness

| Current source | Planned change |
|---|---|
| [tasks.py](../src/spark_eval/tasks.py) and [workloads.py](../src/spark_eval/workloads.py) | Supply planned trial markers, synthetic release codes and shared prefixes by stable key. Preserve intentional sharing within a prefix test |
| [sessions.py](../src/spark_eval/sessions.py) | Save per-session release file values and first-turn markers. Keep A and B distinct. Use fresh private session directories on every run |
| [single.py](../src/spark_eval/single.py) | Freeze revision strings and the final calibrated filler bytes. Record actual token counts on each target. Recalibration is a new size-matched protocol |
| [parallel.py](../src/spark_eval/parallel.py), [stability.py](../src/spark_eval/stability.py), [recording.py](../src/spark_eval/recording.py) | Plan markers, warmups and queue entries before execution. Separate fixed job count from time-limited soak. Compare only the shared workload where a soak length differs |
| [grading.py](../src/spark_eval/grading.py) and [domain.py](../src/spark_eval/domain.py) | Keep verifier nonces, isolation identifiers and run IDs fresh. Never seed the process-wide randomness used for safety or identity |

A repeated prompt can turn a cold test into a cache hit. For controlled cold runs use an independently fresh launch or documented isolation mechanism and verify observed reuse. The operator owns restarts. For warm tests prime the exact prefix once, then append or edit as declared. Record cached-token coverage. If cold state is unknown, withhold a cold-latency claim and retain the functional comparison. A fresh marker is useful for exploration but does not prove a cache miss.

### 4.4 Replay contract and tests

1. Resolve the saved ID, verify the manifest and fixture hashes and show a dry-run diff of every changed setting. Reject tampered or incomplete data. Never load a remote address, credentials or executable command from a replay bundle. Choose the destination explicitly. Confirm a private fixture is authorized for that logical target even when it uses a loopback tunnel.
2. Keep the workload frozen and bind it to a reviewed target. Missing pinned fixtures require recovery from the recorded revision or an explicit new workload. If a separate checkout is needed, place it under the main checkout's `.worktrees/`. Never overwrite edits. Record changed toolchain or harness effects separately.
3. Save a new run ID, `parent`, source manifest digest, change label and launch identity. Persist unresolved planned attempts after interruption. A resume executes outstanding work as a linked continuation with changed cache state disclosed. Keep all original attempts.
4. For historical runs without recoverable inputs, offer **same suite and recorded settings** only. Explicitly label the new run as approximate, issue a new manifest, and keep it outside exact replay comparisons. A changed fixture or grader can support a new series or symmetric offline regrade, never an unlabeled historical delta.

**Acceptance** — simulate two endpoints, shuffle worker completion, restart the runner and compare the planned task bytes. Same inputs survive transport changes. Different repeats differ. An unseeded endpoint still receives matched inputs. Test prefix sharing, warmup, stale and missing bundles, altered template, changed date, interrupted run, and a private destination mismatch. Test that current scores remain readable after private files expire.

## 5. Add tasks that distinguish plausible daily drivers

Borrow the structure of [ds4's coding QA](https://github.com/antirez/ds4/blob/d8d7f5e12b2577042f584db5a46c390a43c2b366/docs/QWEN4_AGENT_QA.md) and its [agent fixtures](https://github.com/antirez/ds4/tree/d8d7f5e12b2577042f584db5a46c390a43c2b366/tests/qwen4_agent_qa). Keep Pi and the same independent grader across engines. Score the repository after each request without feeding hidden results back. Separately test recovery from user-visible evidence. No native engine instrumentation is needed for these tasks.

### 5.1 First expansion, twelve independent cases

Keep the existing 16-case `full-v1`, 17-case confirmation suite and short three-case queue stable. Build a separate versioned expansion. Each row is a distinct original fixture. Implement the first six before spending time on more repetitions of existing tasks.

| Priority | Scenario | Hidden acceptance and decision value |
|---|---|---|
| 1 | Go worker shutdown with a blocked producer | Deterministic handshake, no sleeps needed, bounded failing assertion on base and pass on fix. Separates concurrency reasoning from flaky timing |
| 2 | Bash dispatch review with a valid empty optional field | Catch quoting or argument-boundary defect, avoid a planted but valid case. Tests evidence and false positives |
| 3 | TypeScript rename across two flat modules | Update all consumers, preserve an old public alias, avoid test edits. Measures coordinated changes |
| 4 | Python CLI with a misleading report of sorting failure | Reproduce dropped records at a page boundary, correct the root cause, leave valid ordering alone |
| 5 | Clean parser with suspicious escaping and no seeded defect | Demonstrate a valid counterexample to the complaint and leave files unchanged. Measures unnecessary edits |
| 6 | Read, write and resume a configuration with repeated IDs | Preserve byte-exact identifiers, punctuation, Unicode and repeated substrings in two independent sessions |
| 7 | Python import with partial failure on malformed records | Atomic update or rollback, useful error, no partial output. Test late failures after many valid rows |
| 8 | Go concurrent cache invalidation | Preserve a fresh value under a delayed stale response. Use a deterministic interleaving and verify test discrimination |
| 9 | TypeScript configuration precedence | Differentiate false, zero, empty and missing values across CLI, environment and file. Check backwards compatibility |
| 10 | Bash backup manifest | Spaces, globs, leading dashes and repeated filenames. Require exact output and no unrelated writes |
| 11 | Review with two independent defects and a tempting harmless pattern | Measure defect-level recall and unsupported extra claims. Include alternative valid witness locations |
| 12 | Python investigation across a log and two source files | Identify the first bad transformation, reproduce the observed value, cite supporting lines and explain the causal order |

Include a correct reference solution, known-bad variants and negative controls for every fixture. Test that the base fails for the intended reason and the reference passes repeatedly under the sandbox. Include alternate valid fixes, ambiguous quotes and malformed outputs. Avoid grading prose style via exact string equality where behavior or a structured fact can decide. Keep unambiguous exact strings for identifiers and machine contracts.

Reserve additional **unseen confirmation cases** from actual projects using the [capture workflow](capture.md). Start with a regression in maxbrrr, a CLI bug and a change requiring coordination across modules. Keep a development pool separate from the held-out pool. Rotate before sharing solutions or tuning prompts against those cases. The current collector accepts flat files only. Start with flat modules, then add a separately reviewed bounded tree transfer before real nested repositories. Reject unsafe paths and links, limit depth, sizes and counts, preserve original snapshots on failure.

### 5.2 Persistent change sequence

Prototype a four-request **job queue CLI** on a single disposable repository. Keep one Pi history and the evolving candidate files. Snapshot after every turn, grade a copy in isolation, return only the next planned user message. The current sessions suite supplies persistence and compaction observations. The standard repair runner starts fresh and removes successful workspaces, so it cannot be reused unchanged.

| Stage | User request | Independent checks |
|---|---|---|
| 1 | Add validated submission and preserve a specified output convention for the final handoff | Basic behavior, invalid inputs, compatibility and scope |
| 2 | Add transactional batches and idempotent retry keys | Partial failure rollback, identical retry accepted, conflicting reuse rejected |
| 3 | Add historical status and a streaming input option | Late invalid events still rejected, old submits still work, bounded input processing |
| 4 | Investigate a claimed ordering bug, provide a final summary using the original convention | Correct or reject the diagnosis from evidence, no regressions, instruction followed, clean final state |

Evaluate every stage against all requirements applicable so far. Distinguish newly solved, still missing, regressed, recovered, and blocked. An earlier wrong result is not automatically terminal. Continue when a safe snapshot exists. Report per-stage and all-stage success, final state and successful finish before the deadline separately. A correct snapshot at timeout is different from a completed interaction. Never count cumulative assertions as independent jobs.

Then add matched variants with forced compaction, fresh-process resume, an unrelated competing session, a correct reproduction versus a misleading diagnosis from identical starting snapshots, and a new requirement that supersedes an earlier one. Require observed compaction before crediting a compaction test. Report observable instruction fulfillment separately from any evidence that the instruction remained in history.

### 5.3 Operational tests with application-level oracles

- **Long work.** Run the same change with a small relevant subset, then 32K and 120K reference material and distractors. Require an actual edit using distant information, not just retrieval. Separate allocated capacity, actual depth, fresh input, appended turn and revised earlier text.
- **Queues.** Add a mixed C1/C2/C4 queue containing repairs, review, investigation and exact tool tasks. Use identical ordered jobs and a short foreground edit during a long background prefill. Record queue wait, overlap, first useful action, completions by deadline and starvation. Compare foreground latency to an unloaded run. Keep fixed-length throughput separate.
- **Recovery.** In simulated tests inject an interrupted stream, unavailable tool, failed test, malformed reply and one slow request. In a separate live protocol test safe cancellation and resumption. Verify no duplicate side effects, workspace consistency and a healthy next request. Do not deliberately exhaust shared hosts.
- **Verifier-guided retry.** Compare medium alone, low alone, medium then medium, and medium then low. Trigger only on public tests, invalid schema, impossible citations or out-of-scope edits. Start retries from a clean snapshot, charge detection and retry time and grade every result independently. Low solved 12/15 medium misses in separate historical attempts. Their 77/80 union assumes perfect failure detection. Measure missed failures and unnecessary retries before recommending a policy.

## 6. Run from this Mac against two inference hosts

**Proposed deployment** — keep the Git checkout, campaign definitions, result index, selected baselines and reports on the Mac. Use a dedicated arm64 Linux VM on the Mac as the fixed execution environment for Pi, tools, grading and timed requests. Follow the [macOS and Lima implementation plan](macos-lima-plan.md) to provision and qualify the runner. Run the entire timed suite in the VM so one monotonic clock covers the workload. Keep inference on `t-spark` and the second SSH host. Both read versioned models from the NFS share.

The [current sandbox](../src/spark_eval/sandbox.py) uses Bubblewrap, Linux namespaces, delegated cgroup v2, systemd user scopes and temporary filesystems. It cannot safely run the full Pi suite directly on macOS. A generic container alone is insufficient evidence of isolation. Do not silently run candidate code on the host. Native macOS work can include editing, planning, offline reports and non-executing client checks. If local VM qualification fails, use a dedicated Linux worker under the same isolation checks and create a separate environment baseline.

### 6.1 Qualify this topology before trusting new results

1. **Runner.** Pin the VM image, CPU/RAM, Pi, Python, Node, Go and Bash versions. Install uv and use the repository lock. Sync an exact source snapshot, fixtures and private input bundle into a VM-local filesystem with no writable Mac project mount exposed to candidates. Use VM-local disposable workspaces and caches. Reject a dirty tree for trusted runs unless a full snapshot digest is preserved.
2. **Isolation.** Verify user namespaces, Bubblewrap, systemd delegation, cgroup limits, atomic exchange, offline tools and grader separation. Recheck two CPUs, 2 GiB, zero swap and 128 tasks per isolated scope. Check enough aggregate headroom for four workers and grading. Run known-good, known-bad, resource-limit, network-denial and workspace-escape tests. Fail closed. Keep timing and sandbox changes independently reviewed.
3. **Server lifecycle.** Use a separate operator-side SSH launcher outside the evaluator. On the chosen host check availability, other users, expected mount, immutable artifact, memory guards, logs and endpoint readiness. Start only the intended service, capture its launch identity and stop only the owned invocation after the run. The evaluator connects to a prepared endpoint and never launches, replaces or reconfigures inference. Keep actual host aliases and service details private.
4. **Transport.** Give the VM's trusted runner an explicitly bound loopback endpoint for each SSH tunnel. A tunnel bound to Mac localhost is not automatically visible inside the VM. Terminate forwarding in the runner or provide a restricted private relay. Keep SSH credentials, agent sockets, model mounts and API keys out of tool sandboxes. Confirm expected host, service and model despite identical aliases or ports. Map a private-fixture authorization to the actual destination. Do not expose a server on the LAN by default.
5. **Machine evidence.** Record Mac controller, Linux runner and serving host as separate roles. Reuse [server snapshots](systems.md) and runtime attestations. Collect service identity, accelerator, driver, runtime, power policy, quantization, slots, cache and draft settings. Keep local sandbox limits and pressure separate from remote GPU and service memory. Current host and service monitoring observes the evaluator machine. Add a read-only remote collector or timestamped sidecar import for each inference host. Missing telemetry remains unknown.
6. **NFS.** Pin an immutable artifact manifest with shard, tokenizer, template, embedding and draft digests. Verify once outside measurement and record pre/post identity checks. Detect wrong mount, local fallback, partial snapshot or a changed revision. Report NFS-backed, local staged or mixed residency, concurrent transfers, read latency, page faults and observed I/O where available. Hashing and staging can warm the cache. Keep startup/load, first request and steady operation separate. Never flush a shared host's caches for a benchmark. Run one host at a time for initial comparisons to avoid contention on the share.
7. **Timing and retention.** Record pre/post network latency, client endpoint time, engine-reported time and tool time separately. Use the runner clock for elapsed measurements. Log UTC, clock uncertainty, source and request ID for cross-machine correlation. Do not subtract unrelated clocks or overlapping tool durations. Copy sanitized results and private evidence to their separate Mac stores with digest validation before cleanup. Detect tunnel loss, telemetry gaps, VM sleep and service restarts. Preserve affected attempts and suppress invalid speed claims.
8. **Migration check.** Use one unchanged deployment for two pilots from the new runner. If available, rerun the previous topology under the same task contract to measure the move. December runs co-located tools and inference on the Spark. A Mac-hosted Linux runner changes CPU, GPU contention, memory pressure and network latency. Treat that transition as a new series. Keep the old scores for historical context.

Use a private target registry with logical aliases such as `spark` and `second`. Resolve the actual second machine and architecture during onboarding. Do not assume Linux services, NVIDIA counters, capacity or model support on that machine. Require only the capabilities needed for the planned workload. When hosts differ, report the result as a whole-setup comparison. For an engine-only claim, repeat both builds on the same host.

## 7. Upgrade and baseline workflow

Extend [repeat schedules](repeats.md), [history safeguards](history.md) and the existing raw-speed baseline commands. The current [baseline selector](../src/spark_eval/history.py#L237) accepts raw speed only. Keep that contract separate from a named coding baseline that references a set of run IDs and input manifests.

### 7.1 Proposed CLI walkthrough

These are interface sketches. The workflow below assumes reviewed profiles and externally prepared endpoints. The same saved plan can be scheduled in alternating launch blocks. Planning and comparison must work offline.

```sh
# Before a first scored run, validate the research record and check this launch.
brrr research check --profile flash-low --target spark
brrr preflight --profile flash-low --target spark

# Freeze a five-repeat workload once. Run one scheduled row on the serving host.
brrr campaign plan full --name dec-reference --repeats 5 --inputs paired
brrr campaign run dec-reference --repeat 1 --profile flash-low --target spark

# After all planned rows and required confirmation checks, select explicitly.
brrr baseline propose interactive-c1 --campaign dec-reference
brrr baseline promote interactive-c1 --proposal PROPOSAL_ID

# After an update, review the changed setup and inspect one exact input replay.
brrr replay RUN_ID --target spark --profile flash-updated --dry-run
brrr replay RUN_ID --target spark --profile flash-updated --change engine-update
brrr compare RUN_ID NEW_RUN_ID

# Reuse the whole reference series for a decision, including unchanged successes.
brrr campaign replay dec-reference --target second --profile flash-other
brrr campaign compare NEW_CAMPAIGN_ID --baseline interactive-c1
```

All scored entry points apply review and launch checks automatically. Replaying a full campaign creates a new plan linked to the frozen input set. A proposal validates all attached evidence, including session integrity, relevant held-out confirmation and personal Pi validation for a daily driver. A five-run full suite alone cannot qualify. Return precise missing checks and keep the previous reference until an explicit, atomic promotion.

### 7.2 Campaign tiers and comparison policy

| Tier | Suggested work per setup | Use |
|---|---|---|
| Preflight | Identity, model behavior and tools, runner and transport checks | Establish readiness. Exclude from scored totals |
| Update screen | Existing speed and agent-probe, one short mixed set containing a repair, clean case, defect, investigation and exact-value check | Find breakage cheaply. Replay a recorded row for direct diagnosis |
| Routine comparison | Five original full runs across at least two fresh launches, same planned input per pair, sessions check and the relevant workload | Establish a baseline or compare an update. Show run variation and cost |
| Candidate confirmation | Preselected unseen repairs, mixed queue or foreground workload for the target scope, persistent journey, personal Pi validation | Decide whether to switch |
| Targeted diagnosis | Two extra attempts on each available side per new loss, then ten or more targeted repeats for disputed effects if useful | Identify intermittent failures. Keep out of the original confirmation denominator |

Predeclare the budget and workload mix. Measure the first two pilots before setting time estimates. Alternate AB/BA when both setups are available. When an old build is gone, replay the saved reference plan on the new setup, label it a historical comparison and disclose elapsed time and environment changes. Do not fabricate reference reruns or silently substitute another model.

**Deciding whether to promote**

1. Join by suite version, case, input bundle entry, repeat and trial. Show missing/duplicate jobs, fixture and grader hashes, runner/tool versions, dependency versions, timeouts, cache protocol, concurrency, observed overlap, model, template, engine, OS, firmware, drivers, topology and storage differences. Identity metadata belongs beside the result. A planned upgrade must not invalidate an otherwise matched workload.
2. Evaluate comparability separately for functional outcomes, latency, throughput, reasoning and cache metrics. A changed task is unmatched. A changed grader requires a common regrade or separate series. A changed host allows deployment comparison. Unknown reuse prevents a controlled cache claim. Keep comparisons visible with explicit exclusions.
3. Publish one row per case with pass counts by repeat, lost and gained requirements, deadline failures, always/sometimes/never counts and coverage. Report median and range by run. For paired time ratios use successful matched attempts. Also report total measured wall time divided by verified successes, with failures included. Zero successes yields an undefined cost. Queue elapsed time counts once. Report first-useful-action coverage so absent actions cannot make a setup look faster.
4. Retain the [existing warning thresholds](history.md#regression-thresholds) as initial defaults. Decode decline 5/10%, task slowdown 10/20%, TTFT increase 15/30% indicate warning/candidate. Calibrate against unchanged reruns. A new missed critical defect, invalid call or loop warrants investigation. A confirmed leak vetoes promotion. A crash or lockup is an immediate incident. Distinguish an intentional guard stop from a crash.
5. Report both job count and distinct task count. For enough distinct tasks, resample paired task groups retaining all repeats and show sensitivity to task mix. For small suites print individual results and a leave-one-task-out check. Never claim significance from many repetitions of a single defect. Show the cases driving the gap, including an outcome when the largest contributor is removed.
6. Return **regression detected**, **no regression observed in this coverage**, **improvement supported**, or **insufficient evidence**, with reasons per scope. Track incomplete jobs, pending findings and setup failures. Store the previous baseline, evidence digests and promotion rationale. No auto-promotion. A missing baseline stays missing.

## 8. Implementation order and definition of done

The [Pi experiment plan](pi-experiment-plan.md) adds acceptance criteria to this sequence. In step 2 separate the fixed job from the declared intervention. In step 3 verify adapter routing and harness activation. In step 4 qualify a no-op hook against stock Pi. In step 5 add tool-choice and recovery probes. In step 6 report the incremental benefit of each change and their interaction on held-out work.

Each increment should ship with schema or protocol versions where semantics change, an offline test and updated operator documentation. Keep new protocols opt-in until qualified. Apply the research requirement to all scored paths together once the compatible profile records are available.

| Order | Deliverable and main files | Exit test |
|---|---|---|
| 1 | Offline assessment projection, historical import and evidence coverage in `domain.py`, `analysis_tasks.py`, `history.py`, `repeats.py`, `viewer.py` | Read all tracked v1 runs unchanged. On the December examples explain the 55/65/74 totals without inference. Render the same counts across all output formats |
| 2 | Private input manifests, new run lineage, paired planning and replay in `workloads.py`, `tasks.py`, `pi.py`, `sessions.py`, `single.py`, `parallel.py`, `repeats.py` and CLI | Fresh, paired, replay and legacy fallback pass simulated endpoint tests. Detect drift and missing evidence before dispatch |
| 3 | Research records, shared reasoning resolution, preflight and launch evidence in `config.py`, `cli.py`, `single.py`, `pi.py`, `telemetry.py` | Exercise one Flash Next and one Qwen4 record plus fake unsupported and stale builds. No scored path bypasses review |
| 4 | Mac controller and isolated Linux runner recipe, target registry, inventory and remote telemetry import in `inventory.py`, `transport.py`, `telemetry.py`, operator docs | Pass Linux sandbox and toolchain tests, then two unchanged pilots on the Spark. Qualify the second host independently. Verify report attribution and tunnel-loss handling |
| 5 | Rich verifier outcomes, blinded adjudication, first six fixtures and mixed queue in `_grader.py`, `tasks.py`, `analysis_tasks.py`, `parallel.py`, fixtures | Preserve v1 checks. Distinguish assertion failure, timeout and missing evidence. Prove each fixture rejects a known bad answer and accepts its reference |
| 6 | Coding baseline sets, replay diff and decision reports in `history.py`, `repeats.py`, `viewer.py`, CLI | Explicitly select a new-topology baseline. Simulate an engine upgrade, a lost repair with equal total score, incomplete evidence and a rollback |
| 7 | Persistent repository changes, remaining six tasks, held-out captures and retry policy in `sessions.py`, `sandbox.py`, `capture.py`, fixtures | Demonstrate a late regression after earlier success, resume with and without observed compaction, absence of hidden feedback and correct full-journey timing |

**First live milestone** — after increments 1–4, freeze two comparable single-agent plans for Flash Next low and medium on the Spark with a fixed host cache and unchanged launch recipe apart from effort. Verify the research mapping, measured reasoning and task-level cost. Replay one of those rows unchanged, then against the second host if it supports the same workload. Add Qwen4 low as a separate deployment. Validate the first grading breakdown before starting an extensive sweep. Use the expanded confirmation work before replacing a daily driver.

**Verification discipline** — use the locked uv environment, simulated endpoints, temporary histories and synthetic transcripts. Run `uv run ruff check`, `uv run ruff format --check`, `uv run ty check src` and `uv run pytest` before merging. Run isolation and toolchain tests on the qualified Linux runner. Keep live inference explicitly separate from the test suite. Give sandbox changes and timing changes independent review. Extend [operations](operations.md), [history](history.md), [workloads](workloads.md), [systems](systems.md) and [telemetry](telemetry.md) as each feature lands.
