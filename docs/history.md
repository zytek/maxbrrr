# History, baselines and regression review

**Agreed storage policy.** Keep compact sanitized JSON results, named baseline references and Markdown reports in Git. Exclude raw traces, diffs, full transcripts and large telemetry. Private project material stays local. The initial thresholds and comparison modes are agreed. Record fields remain proposals.

## What a run would remember

| Record | Minimum useful details |
|---|---|
| Identity | Immutable run ID, UTC time, evaluator revision, suite and rubric version, intended change, reference run ID |
| Machine | Spark identifier, driver, runtime, power settings, temperature, memory headroom, competing load and interference flags |
| Engine | Source commit or image digest, local modifications, resolved launch settings, actual server metadata, runtime kernels, KV and recurrent precision, slot and cache policy |
| Model | Target and draft IDs, revisions and content hashes, quantization, tokenizer, chat template, routing and speculation, requested and effective flags |
| Harness | Pi version, provider, tools, instructions, sampling and reasoning parameters, compaction settings, concurrency and scheduling |
| Case | Fixture revision, prompt and grader hashes, trial, seed if honored, cold or warm prefix, token and time budgets |
| Attempt | Per-phase durations, token counters and source, calls, retries, compaction, stop reason, exit status, validation outcomes and error category |

Use an allowlist for recorded settings. Keep secrets and personal paths out of shared summaries. Missing values stay missing. A typo in the model alias or a silent fallback to different weights should be visible before comparison.

## Engine profiles and evidence

A reusable profile names an endpoint, model, intended engine and weight revisions, context, reasoning, sampling, cache and draft settings. Snapshot the profile per run. Store observed settings separately with their evidence sources. Warn on contradictions and mark unobservable values unverified. A model alias alone does not establish a weight revision.

## Attempts and confirmation

Start each selected task once. When a formerly passing task fails, schedule two more attempts on the candidate and two on the reference if available. The repeat policy is configurable and respects time budgets. Never launch or replace another server just to obtain a reference retry. Preserve the initial outcome, distinguish within-session tool retries from fresh attempts and record missing comparisons. Report reproducible failures, intermittent failures and inconclusive results separately.

## Proposed storage and comparison

- Commit compact manifests, sanitized per-case records and named baseline references in Git. Keep bulky raw traces, telemetry, generated patches and sandbox output local with a documented retention policy. A report should remain readable if those files expire. Terminal and Markdown reports share the same saved JSON evidence. A later offline HTML viewer should consume it without rerunning the benchmark.
- Preserve each attempt. A rerun gets a new identity linked to the earlier attempt. Mark incomplete campaigns and display missing cases. Never rewrite a failing attempt into a success after retrying.
- Select an explicit reference per use case, such as interactive Pi or four-agent work. Preserve the previous reference when a human promotes a replacement. Engine upgrades, weights and parameter changes are comparison dimensions.
- Match on task, grader, protocol, limits, concurrency, cache state and trial where meaningful. Show every changed dimension before a delta. Multiple changed settings permit a whole-setup comparison but cannot isolate one cause.
- Run a short pilot twice on the same setup to estimate normal variation. Alternate the order of baseline and candidate when practical. Prefer paired wall-time ratios for identical successful cases. Show individual results when there are too few observations for meaningful percentiles.
- Flag a new failed repair, unsupported critical finding, malformed call, timeout or lost constraint for inspection. Repeat disputed cases on both profiles. Distinguish reproduced regressions from noise, infrastructure failures and insufficient evidence. Apply the thresholds below. Only explicit approval can promote a baseline.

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

Keep independent references for `interactive-coding`, `parallel-coding-c2`, `parallel-coding-c4`, `code-review`, `long-context` and `raw-speed`. Within each workload distinguish the overall reference from an engine-specific one. For example, compare a Hibana upgrade to the previous Hibana build before comparing it to the preferred C4 setup. A faster C4 result leaves the interactive reference unchanged.

Classify each setting as **verified** by runtime evidence, **declared** in a profile or **unknown**. Preserve both sides of any conflict. Allow exploratory runs. Block trusted promotion for missing critical information or contradictory evidence. The [first milestone](implementation.md#m1-acceptance-checks) proposes the initial checks. Require an unambiguous workload and scope for promotion. If a reference is missing, show the available evidence and leave deltas unavailable. Never substitute the most recent run.

## Workspace retention

Save sanitized results and a local patch before removing a successful workspace. Keep failed workspaces locally by default. Keep patches, raw logs and workspaces outside tracked history. Provide an explicit cleanup command with age and size filters. Removing local evidence must leave the saved verdicts, timings and baseline links intact.
