# Design and decision tree

## Scope supplied by the user

One DGX Spark, multiple inference engines, Pi as the real coding harness. Compare tokens per second and wall time, track regressions over time, and check whether speed changes preserve useful capability and reliable operation. Prioritize one session and two to four concurrent sessions. Keep eight optional. Prefer a 256K serving ceiling and inexpensive recurring tests. Include both authors' benchmarks and our own tasks. Design comes before implementation.

## Proposed user workflow

1. **Identify the candidate.** Record engine build, weight revisions, runtime options, Pi profile and hardware state. Name the exact change being tested.
2. **Choose a question.** A parameter change calls for a short performance check. A new quantization calls for paired quality checks. A possible daily driver needs live Pi runs and a concurrency check.
3. **Run a fixed set of cases.** Separate warmup and cold-start timing. Use the same task inputs, limits, harness version and judging rules on each side. Save failures even if a run is interrupted.
4. **Compare against a named reference.** Show matched cases, changed settings, newly broken tasks, fixes, time deltas and uncertainty. Drill down to the actual tool sequence when an agent got stuck.
5. **Decide.** Keep separate recommendations for interactive work and parallel throughput. A fast run never replaces an accepted baseline automatically.

Example question for the first iteration — can a faster profile keep the same review findings and repair success while cutting end-to-end time? A raw serving run can explain a change, but cannot settle that question by itself.

## Round 1 decisions

All six decisions were accepted on 23 December 2026. Detailed protocols remain open.

| ID | Choice | Agreed direction | What it decides next |
|---|---|---|---|
| Q1 | What wins? | Require preserved correctness and reliability, then prefer lower single-session time. Rank C2/C4 separately by successful work per hour. | Failure policy, tie breakers, comparison thresholds |
| Q2 | What is quick? | Per warm profile, target 2–3 min for speed, 5–10 for quality, 20–30 for agent, 30–45 for parallel and 1–2 hours for extended. | Item counts, repetitions, token and time caps |
| Q3 | Where do tasks come from? | Mix deterministic fixtures, selected real project tasks and lightweight open-source subsets. Private material stays local. | Languages, project selection, test oracles, licensing and privacy |
| Q4 | What should Pi reproduce? | Use a frozen controlled profile for regression history and a separate personal profile to validate everyday use. | Tools, instructions, extensions, sampling, context and sandbox |
| Q5 | Who owns the server? | Connect to an existing local endpoint in v1. Keep future lifecycle automation separate. | Launch adapters, GPU coordination, config discovery and warmup |
| Q6 | What should Git remember? | Version compact sanitized JSON, Markdown reports and baseline references in Git. Ignore raw traces, diffs and large telemetry. No database initially. | Retention, replay, redaction and storage layout |

## Later rounds

- Q1 + Q2 → choose acceptable performance noise, when to repeat, what counts as a regression, and what happens if a task reaches its limit.
- Q2 + Q3 → choose the first small set of review, investigation and repair tasks. Identify private holdouts and any lightweight external subset.
- Q3 + Q4 → specify the environment available to Pi, allowed edits, independent verification, review triage and long-task milestones.
- Q4 + Q5 → pin the model and template contract, maximum active context, compaction policy, cache state, request mix and parallel scheduling.
- Q1 + Q5 + Q6 → settle identifiers, trusted configuration evidence, historical imports and how incompatible runs appear in comparisons.
- Resolve remaining trade-offs, walk through one speed change and one quality regression, then ask for explicit design confirmation before implementation.

## Proposed boundaries

The shared part would record cases and outcomes. Separate adapters could observe a streaming API, drive Pi, or import an engine's own output. A judge would inspect the final workspace independently of the model. A comparison would read saved records without a running GPU. Basic runs should work without an external evaluation platform, a database server or a second model acting as judge.

The first useful implementation would be a tiny end-to-end slice of the agreed workflow. Leave engine installation, model downloads, automatic upgrades, a dashboard and full benchmark campaigns outside that slice.
