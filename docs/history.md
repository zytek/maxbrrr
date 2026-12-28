# History, baselines and regression review

Use [frozen inputs](replay.md) for new comparisons, [requirement-level evidence](assessment.md) and [blind adjudication](adjudication.md) for disputed grades, and [coding selection](coding.md) for explicit Pi baselines. Server [sidecars](sidecar.md) remain private and are rechecked during selection.

**Agreed storage policy.** Keep compact sanitized JSON results, named baseline references and Markdown reports in the [separate results repository](operations.md#using-a-separate-data-checkout). Exclude raw traces, diffs, full transcripts and large telemetry. Private project material stays local. See the [version 1 archive contract](https://github.com/zytek/maxbrrr-results/blob/main/docs/archive.md) for implemented fields and joins. The target coverage below includes evidence that some deployments cannot provide.

The [December import and regrading protocol](diagnostics.md#import-and-regrade-offline) retains original request metrics, linked corrections and privately stored answers. The [telemetry guide](telemetry.md) defines the optional run-wide counters.

The [machine inventory](systems.md) keeps client and server evidence distinct and highlights stable configuration changes. Validation records are excluded from promotion.

## Comparison safeguards

The [December review](implementation-review.md) defines the measurement version boundaries. A Pi task that exceeds its time, output or request budget is a failed attempt. Environment and adjudication errors stay unresolved. Keep reliability incidents visible even if every graded answer passed.

Separate paired functional counts from eligible wall-time pairs. For standalone work, withhold wall-time changes on different stops, failed prefixes, missing or substantially different input lengths, changed cache evidence or a cached fraction gap above ten percentage points. Unknown reuse on both sides permits exploratory observations only. An invalid parallel workload suppresses per-job timing changes as well as dedicated loaded comparisons.

## Target evidence for each run

| Record | Minimum useful details |
|---|---|
| Identity | Immutable run ID, UTC time, evaluator revision, suite and rubric version, intended change, reference run ID |
| Machine | Spark identifier, driver, runtime, power settings, temperature, memory headroom, competing load and interference flags |
| Engine | Source commit or image digest, local modifications, resolved launch settings, actual server metadata, runtime kernels, KV and recurrent precision, slot and cache policy |
| Model | Target and draft IDs, revisions and content hashes, quantization, tokenizer, chat template, routing and speculation, requested and effective flags |
| Harness | Pi version, provider, tools, instructions, sampling and reasoning parameters, compaction settings, concurrency and scheduling |
| Case | Fixture revision, canonical fixture, serialized request and grader hashes, trial, seed if honored, intended cache protocol and observed reuse, token and time budgets |
| Attempt | Per-phase durations, token counters and source, calls, retries, compaction, stop reason, exit status, validation outcomes and error category |

Use an allowlist for recorded settings. Keep secrets and personal paths out of shared summaries. Missing values stay missing. A typo in the model alias or a silent fallback to different weights should be visible before comparison.

## Engine profiles and evidence

A reusable profile names an endpoint, model, intended engine and weight revisions, context, reasoning, sampling, cache and draft settings. Snapshot the profile per run. Store observed settings separately with their evidence sources. Warn on contradictions and mark unobservable values unverified. A model alias alone does not establish a weight revision.

## Attempts and confirmation

For an initial screen, start each selected task once. When a formerly passing task fails, schedule two more attempts on the candidate and two on the reference if available. The repeat policy is configurable and respects time budgets. Never launch or replace another server just to obtain a reference retry. Preserve the initial outcome, distinguish within-session tool retries from fresh attempts and record missing comparisons. Report reproducible failures, intermittent failures and inconclusive results separately.

## Repeat methodology

Select the workload and comparison budget before examining results. These defaults apply to coding comparisons. Raw speed, context and soak protocols retain their own sample sizes.

| Purpose | Budget per configuration | Interpretation |
|---|---|---|
| Quick | One suite run | Find obvious breakage. Keep out of baseline promotion. |
| Routine | Five complete runs across at least two fresh server launches | Estimate run-to-run and task-level variation. Show the launch grouping. |
| Targeted | Ten or more repeats of disputed tasks on both sides | Diagnose close decisions. Keep separate from the suite and confirm any recommendation on a fresh full comparison. |

Pair the same fixture revisions and trial numbers. Alternate which engine goes first, for example AB, BA, AB, BA, AB. Balance first requests, warm-up, cache policy, client load and thermal state. Record other workloads and engine restarts. Two runs against one live process share state. Flag missing launch evidence or incomplete coverage. Report setup and failed starts separately from measured suite time. Never silently replace a failed member of a pair.

**Sampling.** Keep the intended production sampling settings. If both endpoints accept seeds, draw a different seed for each repeat and reuse that ordered list on both sides. Retain the list for future comparisons. A client request does not prove that the server used the seed. Different tokenizers, samplers, kernels, speculative paths and scheduling can diverge even with identical seeds. Where seeds are unsupported, prefer an explicitly unseeded comparison on both sides. Pair by workload and repeat, disclose the limitation and keep failed seeded attempts separate. Use greedy or single-seed replay as a separate diagnostic. Preserve randomized isolation markers and avoid exposing their values.

**Reporting.** Show each suite score and time, median and range of suite wall times, pooled passes over attempts, and total measured suite seconds divided by total validated successes. Include time spent on failures. For example, 300 s with 15 passes and 240 s with 10 passes cost 540 / 25 = 21.6 s per pass. Zero successes leaves this ratio undefined. Concurrent runs use elapsed wall time once. Disclose pending, interrupted and blocked cases separately. Show coverage for missing timing, token and first-useful-action evidence. Include slow cases, per-task passes over repeats and which tasks always, sometimes or never pass. Attribute changes using tool and grading time, turns, output tokens and reasoning where available. Reasoning may already be included in output counts.

Compare successful matched cases alongside all-attempt costs. A fast failure can improve wall time. Check quality and tool integrity before using speed to choose a deployment. Stable failure of one task needs a different investigation from failures scattered across tasks. Do not treat repeated observations of the same fixtures as independent samples of new tasks. Avoid percentile or statistical certainty claims from a handful of runs. Existing eligibility and promotion rules still apply.

## Proposed storage and comparison

- Commit compact manifests, sanitized per-case records and named baseline references in Git. Keep bulky raw traces, telemetry, generated patches and sandbox output local with a documented retention policy. A report should remain readable if those files expire. Terminal and Markdown reports share the same saved JSON evidence. The [offline HTML viewer](viewer.md) consumes it without rerunning the benchmark.
- Preserve each attempt. A rerun gets a new identity linked to the earlier attempt. Mark incomplete campaigns and display missing cases. Never rewrite a failing attempt into a success after retrying.
- Select an explicit reference per use case, such as interactive Pi or four-agent work. Preserve the previous reference when a human promotes a replacement. Engine upgrades, weights and parameter changes are comparison dimensions.
- Match on task, grader, protocol, limits, concurrency, cache state and trial where meaningful. Show every changed dimension before a delta. Multiple changed settings permit a whole-setup comparison but cannot isolate one cause.
- Run a short pilot twice on the same setup to check the protocol. Calibrate normal variation over repeated unchanged runs. Alternate the order of baseline and candidate when practical. Prefer paired wall-time ratios for identical successful cases. Show individual results when there are too few observations for meaningful percentiles.
- Flag a new failed repair, unsupported critical finding, malformed call, timeout or lost constraint for inspection. Repeat disputed cases on both profiles. Distinguish reproduced regressions from noise, infrastructure failures and insufficient evidence. Apply the thresholds below. Only explicit approval can promote a baseline.

## Fallbacks

Preserve the original failure, requested parameters, observed parameters and reason for any retry. A change to context, tools, sampling or workload creates a separate linked case. Never count that result toward the original case or substitute it in a paired comparison. For example, a 50K success after a 100K rejection leaves the 100K attempt failed. Flag unexpected server-side changes even when the response completed normally.

## Measurement eligibility

Report attempted, completed, valid and comparable counts separately. Keep every failure visible. Apply the following rules per case and metric before calculating deltas.

- Require a successful response with valid content or schema-valid tool arguments as appropriate. Record actual output length and stop reason. Separate natural stops from forced-length trials and flag materially different lengths. Retain valid timing observations even when a fixed-length comparison is unavailable.
- Before measuring, specify the timing source, token accounting including reasoning, acceptable output length range and stop reasons for each case. Exclude mismatched counts, lengths or stops from controlled decode comparisons.
- Use authoritative completion counts and compatible timing boundaries. A client decode estimate requires at least two generated tokens and distinct first and last payload times. Those minima alone cannot establish trustworthy timing. Label batched estimates and keep opaque buffering descriptive only. Exclude affected rates from decode deltas and promotion while preserving usable end-to-end timings. Never equate chunks with tokens or compare a client estimate directly with server decode. Tool-only replies can have actionable latency without visible-text latency.
- Match on canonical workload and [cache protocol](workloads.md#cache-scenarios). Record exact request hashes separately. Unknown reuse permits exploratory timing. Claims about the effect of cache hits require confirmed comparable state.
- For trusted raw-speed promotion require all ten valid responses and usable measurements for the claimed metrics. A completed queue with invalid calls, unusable required timings or missing required counters cannot qualify. Show exclusion reasons and preserve other usable evidence.

## Confidence and confirmation

Show sample counts, observed spread, paired changes and whether changes exceed normal variation for the same setup and protocol. Two pilot runs check that the protocol works. Collect additional unchanged runs before treating the warning thresholds as calibrated. Show individual observations for sparse cases. If noise or coverage prevents a conclusion, say so.

Use the [evidence levels](workloads.md#evidence-levels) to separate quick screening from daily-driver selection. On both profiles run the same predefined confirmation tasks and repetitions, including earlier successes. Pair by task and trial, alternate order where practical and preserve the original first attempts. Failure-triggered retries diagnose instability and stay out of the planned confirmation sample. Missing reference trials, unresolved findings or incomplete required evidence block daily-driver promotion.

| Report wording | Evidence |
|---|---|
| Regression detected | Reproduced degradation under matched conditions or an immediate critical failure under the rules below |
| No regression observed | No regression found in the stated cases and trials. Limit the conclusion to that coverage. |
| Insufficient evidence | Missing pairs, incompatible measurements, unresolved outcomes or noise prevent a decision. |
| Improvement supported by repeated measurements | Repeated matched gains exceed observed variation. A daily-driver recommendation also requires preserved correctness and reliability on confirmation. |

Report speed, quality and reliability separately. A raw-speed baseline alone cannot authorize a coding recommendation.

## Regression thresholds

Compare like-for-like measurements against a nonzero reference. A warning calls for inspection. A regression candidate needs confirmation except for crashes and lockups. These are starting points for calibration.

| Change relative to baseline | Warning | Regression candidate |
|---|---:|---:|
| Decode throughput falls | 5% | 10% |
| Task completion time increases | 10% | 20% |
| Time to first token increases | 15% | 30% |
| Previously passing task fails, new invalid tool call or reasoning loop | First observation | Confirmed on rerun |
| Server crashes or locks up | Immediate | Immediate |

**Controlled** comparisons isolate a single change and disclose any other differences. **Best available** comparisons rank complete deployments under the same tasks and scoring rules. A win in the second category does not identify which component caused it. Report reviewer false positives and missed bugs separately from repair failures.

## Example comparison, invented for design review

| Paired case | Reference | Candidate | Readout |
|---|---|---|---|
| Fix UTF-8 streaming | Pass, 80 s | Pass, 60 s | 25% less elapsed time |
| Review clean change | Correctly clean, 24 s | Invented blocker, 15 s | New review error |
| Repair nested options | Pass, 90 s | Timeout at 120 s | New failure |

The candidate is faster on the only matched success. It failed two previously passing tasks. Report 1/3 versus 3/3, retain all three attempts, and investigate before promotion. This example is illustrative and must never enter benchmark history.

## Existing evidence on this machine

The December vLLM work under `~/git/local/vllm/` gives us fixtures and historical context.

- `measure-dec.sh` manages a server, GPU lock, logs and warmup. Its lifecycle differs from a client attached to an already-running endpoint.
- `coding-probe.py` has four short Python problems and three variants sharing a prefix. `coding_repairs.py` adds four repairs. Reuse the sandbox and grading ideas after review. Keep correlated variants grouped when interpreting quality.
- `record-dec.py` writes compact reports under `reports/dec-2026/`. Some older rows lack visible latency, reasoning counts or finish reasons. The protocol changed from 768 output tokens with thinking off to 4,096 with thinking on. Fingerprint each actual run before comparison.
- `perf-probe.py` offers a quick fixed-length decode check. Its minimum-token and EOS options are backend-dependent. The optional near-limit probes rely on tokenization support that some endpoints lack.

If imported, retain the original source path, checksum and scoring protocol under a separate historical series. No automatic promotion to Pi baselines. No old results have been copied in this design phase.

## Local discovery notes

Pi 1.11.0 exposes thinking level on its CLI. Its model configuration also supports sampling parameters and output limits. A requested thinking level can be clamped. Check the actual request where possible and keep the distinction between the requested level, the transmitted value and what the server confirms. A boolean thinking toggle alone cannot establish medium versus high effort.

The installed NInfer and Hibana documentation describes health and model discovery via `/health` and `/v1/models`. Look for additional startup and runtime evidence at NInfer's `/monitor/info` and Hibana's `/get_server_info`. Treat availability and field names as version-specific. Capture only approved fields. These notes come from documentation inspection without live endpoint calls.

## Baseline selection

Keep independent references for `interactive-c1`, `interactive-c2`, `interactive-c4`, `unattended-c2`, `unattended-c4`, `code-review`, `long-context` and `raw-speed`. Within each workload distinguish the overall reference from an engine-specific one. For example, compare a Hibana upgrade to the previous Hibana build before comparing it to the preferred C4 setup. A faster C4 result leaves the interactive reference unchanged.

An eligible first reference may be set explicitly without a superiority claim. Replacements require matched evidence against the existing reference. For coding recommendations apply these rules.

- Show both passed, both failed, newly passed and newly failed by task and trial. Equal totals can hide a lost repair. Investigate every newly failed task before promotion. Unresolved intermittent failures leave the decision inconclusive.
- Require the short session correctness check. Confirmed cross-session leakage vetoes promotion. Validate a daily driver with the personal Pi profile alongside controlled evidence.
- Require [verified load](workloads.md#concurrency-scenarios) at the advertised concurrency for each concurrent recommendation. Keep interactive latency and unattended successful tasks/hour separate.

Classify each setting as **verified** by runtime evidence, **declared** in a profile or **unknown**. Preserve both sides of any conflict. Allow exploratory runs. Block trusted promotion for missing critical information or contradictory evidence. Critical settings include engine build, weight identity, context, sampling, reasoning and applicable cache and speculation controls. Distinguish an explicit disabled setting from missing evidence. A profile declaration documents intent. A declared-only critical setting leaves the run exploratory until corroborated. Require runtime evidence for claims about actual settings, especially the parameter being tested. Show declared-only settings in reports and restrict claims to what the evidence supports. Apply [measurement eligibility](#measurement-eligibility) before promotion.

Require an unambiguous workload and scope for promotion. If a reference is missing, show the available evidence and leave deltas unavailable. Never substitute the most recent run.

## Workspace retention

Save sanitized results and a local patch before removing a successful workspace. Keep failed workspaces locally by default. Keep patches, raw logs and workspaces outside tracked history. Provide an explicit cleanup command with age and size filters. Removing local evidence must leave the saved verdicts, timings and baseline links intact.
