# Workloads and scoring

The [coding workflow](benchmark-workflow.md#run-one-matched-experiment) adds a four-case screen, six new cases, a fixed mixed queue, [tool decisions](tool-decisions.md) and a [persistent repository journey](journey.md). The original full suite still has 16 cases.

Time targets apply per already-warm profile, excluding engine startup. The optional stability duration is an initial pilot target. The speed matrix and strict scoring rule are agreed. Pilot the remaining subsets to determine what fits. Record over-budget attempts explicitly. Never silently omit the slowest cases.

| Check | Time target | What it answers | Coverage |
|---|---:|---|---|
| Speed | 2–3 min | Did this parameter affect serving? | Warmup followed by [ten measured requests](#speed-protocol) at C1. |
| Agent probe | 2–5 min pilot target | Does the next action use the tool result? | [Scripted turns](#agent-probe) with interleaved sessions. |
| Context curve | Variable | How does the same turn behave as context grows? | [Fixed operation](#context-curve) across eight sizes. |
| Quality | 5–10 min | Did easy-to-score behavior break? | A few short repairs, one exact tool-call test, one constrained edit and one clean review control. |
| Agent (Pi) | 20–30 min | Does the agent finish common work sooner? | One review, one investigation and one repair in separate fresh sessions. |
| Parallel | 30–45 min | Does a second or fourth session delay the others? | Same queue of independent tasks at C1, C2 and C4. C8 by request. |
| Extended | 1–2 hours | Can the agent retain constraints and recover after compaction? | Multi-file change with a failing test, intermediate evidence and a final integration check. |
| Stability | 10–15 min | Does performance or reliability degrade over time? | Mixed requests, cancellations and session turnover. Longer soak optional. |
| Upstream | Explicit run | Can a published effect be reproduced? | One pinned subset from [the authors' methods](upstream.md). Keep its original timing and scoring. |

Keep a short fixed-output performance probe separate from naturally stopping coding tasks. Forcing a minimum output or ignoring end tokens is engine-specific. If only one engine supports it, switch both to a shared protocol or label the measurements incompatible.

## Evidence levels

| Level | Scope | Decision supported |
|---|---|---|
| Smoke | A simple coding response, structured output and a valid tool call | Can the endpoint handle the required protocol? |
| Screening | Quick quality checks plus three Pi tasks covering review, investigation and repair | Is the candidate worth a larger comparison? |
| Confirmation | All 16 fixtures, representative real-project work including a repair, clean and defective reviews, repeated paired trials | Is there enough evidence for the intended daily workload? |

Freeze the confirmation set and repetition count before running either side. Choose the [repeat budget and sampling policy](history.md#repeat-methodology) independently of suite size. Use the [confirmation rules](history.md#confidence-and-confirmation). The short screening budget excludes confirmation.

## Initial task collection

| Language | Defective review | Clean review | Investigation | Repair |
|---|---:|---:|---:|---:|
| Python | 1 | 1 | 1 | 1 |
| Go | 1 | 1 | 1 | 1 |
| TypeScript | 1 | 1 | 1 | 1 |
| Bash | 1 | 1 | 1 | 1 |

Freeze the selected subset and ordering for each quick suite. Keep multi-file, longer tasks in extended runs. A case may originate in a real project. Retain the starting revision and hidden fix or test revision separately. Reproduce the original failure and validate the reference fix before admitting a captured task. Keep private source, history and reference patches outside shared fixtures. Automatic capture is a later feature.

## Candidate Pi tasks

| Task | Pi sees | Independent evidence |
|---|---|---|
| Review a change | Patch with a plausible pagination boundary bug and unrelated cleanup | Match the affected behavior, location and triggering input. Count missed defects, duplicate claims and unsupported findings. Require no edits. |
| Review a clean change | Similar patch with the boundary handled correctly | No invented blocking findings. Adjudicate previously unknown real defects before counting false positives. |
| Find a bug | Intermittent UTF-8 streaming failure and a small source tree | Reproduce the failing split, identify the faulty operation and explain the cause. Keep investigation distinct from repair. |
| Repair | Failing CLI option precedence under nested configuration | Hidden cases cover explicit false, missing and overridden settings. Existing suite passes and tests are intact. |
| Longer change | Requirement across parser, API and CLI, with a compatibility constraint stated early | Check intermediate milestones, backwards compatibility and final tests. Inspect unnecessary edits, loops and recovery. |

The agreed languages are Python, Go, TypeScript and Bash. The fixtures above are illustrative. Pin starting tree, prompt, tests, rubric and allowed tools together. Use deterministic evidence first. Optional Codex judging follows the policy below. Preserve unresolved findings as pending and exclude them from claims of improvement. Avoid scoring reviews by text similarity or number of comments.

For review scoring, request an explicit verdict and structured findings with location, triggering conditions, affected behavior and supporting evidence. Match each finding to at most one seeded defect and credit each defect once. Track duplicates separately. A clean verdict requires an explicit assessment. Send plausible unseeded defects or ambiguous matches to adjudication and block promotion while unresolved.

## Isolation and optional judging

Use Bubblewrap for task commands. Expose a writable disposable workspace, read-only tools and preinstalled dependencies. Deny network access to task commands and keep personal files, credentials, other repositories and grading assets inaccessible. Apply CPU, memory and elapsed-time limits. Pi communicates with the inference server outside the command sandbox. Constrain its file tools to the same task boundary. Run independent tests in a separate restricted workspace.

Codex judging is opt-in. Blind it to the engine identity. Provide only the task, relevant code or patch, deterministic results and a versioned rubric. Record the judge model, rubric revision, structured findings and supporting evidence. Require explicit permission before sending private code. A subjective verdict cannot reverse a failed deterministic check. Keep judge time separate from agent time.

## Controlled Pi settings

Use Pi's default tools (`read`, `bash`, `edit`, `write`) in a fresh isolated workspace. Keep personal extensions, skills and unrelated instructions out of controlled runs. Preserve the separate personal profile for everyday validation.

| Requested reasoning | Intended use |
|---|---|
| Off | Raw serving and basic coding |
| Medium | Everyday agent tasks |
| High | Difficult reasoning and extended work |

Allow overrides when the model card recommends or discourages a level. Record requested and effective values, the card revision and the reason. Report a setting the endpoint cannot confirm as unverified. Disclose mismatches before any controlled comparison.

## Pi measurement contract

Installed Pi 1.11.0 documents JSON mode in `/usr/lib/pi-coding-agent/docs/json.md`, usage in `message-types.md` and compaction in `settings.md`. Recheck when Pi changes.

- Use one fresh Pi session per independent task. Drive print-mode JSON for a single instruction and consider RPC when later instructions must depend on earlier events. Capture the effective provider, thinking level, tools, instructions, extensions and template.
- Timestamp the prompt, first reasoning delta, first visible answer, first tool call, tool start/end, last model output, settled agent, process exit and independent validation. Stream output continuously and keep stderr separate. An agent turn can end before a retry. Wait for final settlement and check the exit status.
- Count each assistant message's final usage once. Streaming usage can be cumulative. Separate cached input, uncached input, output, reasoning and compaction where observable. Never add reasoning twice when already included in output. Mark unavailable counters explicitly.
- Ordinary wall time runs from dispatch until the settled result. Also report time through validation, time inside tools and startup. Overlapping tool calls can make summed durations exceed elapsed time. Do not infer server decode by subtracting tools from total wall time.
- Use isolated writable task copies, outside the user's active checkout. Give the agent only the intended local model endpoint and fixture resources. Keep personal sessions, credentials, hooks, unrelated instructions and grading tests outside the agent's reach. Pi's offline option alone does not isolate a shell. Run generated code and the independent grader in separate restricted environments. Record missing dependencies as setup failures.

## Context and compaction

**A 262,144-token ceiling is compatible with earlier compaction.** Align the engine's accepted limit and Pi's advertised context window. Pi's documented defaults reserve 16,384 tokens and retain about 20,000 recent tokens during automatic compaction. With a 262,144 window, the nominal threshold is 245,760 tokens. More reserve moves it earlier. Actual usage includes tools, prompts and generated content. Record the trigger, input size, summary time, tokens consumed and constraints retained.

| Dimension | Keep separate |
|---|---|
| Advertised limit | Requested server limit, actual server setting, Pi's model metadata and output reserve |
| Active context | Short tasks, 8K/32K repository text and optional 128K or near-limit retrieval |
| Cache | Fresh unique prefix, deliberately reused prefix and post-compaction session |
| Parallel capacity | Combined KV and recurrent state across active slots, queueing, preemption and memory pressure |

The prepared NInfer and Hibana launchers currently default to **131,072**. Validate 262,144 before using that label. A single large request fitting does not guarantee four full windows fit. Start with short active contexts at the agreed ceiling. Run near-limit verification separately, using a prompt small enough to allow the answer.

Target 262,144 for all supporting profiles. Exercise 1–2K, 8K, 32K and 64K active contexts across routine runs, with 128K and 240K as separate stress cases. Compare 128K and 256K serving ceilings with the same shorter inputs to measure reservation cost. Keep early compaction experiments distinct.

## Context curve

Run `context-curve` separately from the M1 speed suite. The [standalone curve](diagnostics.md#context-and-cache) covers retrieval, implementation and repair. Target 1K, 4K, 8K, 32K, 64K, 128K, 192K and 240K active input tokens (K = 1,024). Optional 50,000 and 100,000 token points use the same local protocol. Hold the operation, relevant facts and their placement rule, expected answer, serving ceiling, sampling, cache protocol and output reserve constant. Vary only the surrounding filler, apart from the prescribed cache markers.

For each point show target and actual templated input length, serving ceiling, cache evidence, trial count, TTFT, visible and actionable latency, eligible decode rate, wall time and correctness. Distinguish unsupported size, memory exhaustion, rejection, timeout, truncation, incorrect retrieval and verified success. Unknown actual length leaves capacity unverified. Keep [fallbacks](history.md#fallbacks) separate.

Use sustained latency degradation or retrieval losses to select candidate compaction points. Replay the same Pi conversation with default and earlier compaction, including summary time and subsequent turns. Recommend a threshold only when repeated trials preserve constraints and correctness and improve total time or avoid a demonstrated failure. Record the engine, weights, Pi settings, serving ceiling, output reserve and tested trigger. Leave the recommendation open if evidence is inconclusive.

## Cache scenarios

| Protocol | Construction | Evidence |
|---|---|---|
| `fresh` | Give the warmup and each independent trial a new marker early in the cacheable input, unique across runs. | Record actual token counts and any observed hits, including shared template tokens. |
| `reuse` | Within a sequence retain the original marker and prefix, then change only the suffix. | Compare follow-up latency and cached tokens with the initial request. |
| `resume` | Accumulate tool results, interleave another session and return to the original conversation. | Check retained constraints, leakage and latency after competing work. |

Use equivalent marker variants of fixed token length under the tested tokenizer. Rotate variants across paired experiments. Save the canonical fixture hash for matching and the exact serialized request hash for audit. Record intended protocol separately from observed hits, misses, mixed or unknown state. A unique prefix cannot prove a cold server. Exclude mixed or unverified state from controlled cache claims. Keep post-compaction results distinct.

### Session correctness

In M2 give sessions A and B conflicting, unique project constraints early in short conversations. Have B process unrelated text, then resume both. Require exact answers for each session's own facts and reject leakage of the other's facts. Check actual input size after templating where available. In M4 repeat around forced compaction and near the supported ceiling. Report accepted length, retrieval accuracy, isolation and concurrent capacity independently.

## Agent probe

Run `agent-probe` independently in M2 against the endpoint with a scripted client. Keep these results separate from live Pi scores. Reuse the same fixture in the Pi session correctness check.

1. Supply synthetic repository context and ask for the relevant file. Require a specific read operation and validate the tool name, JSON schema, path and argument values.
2. Return a unique session-specific value available only from that tool result. Require a proposed edit that uses it and validate the edit deterministically.
3. Interleave a second session with a different value. Resume both and require each to use its own value again without exposing the other one.

Score each step, including the follow-up and isolation checks. Record time to a valid call and total time. A call alone cannot pass the probe.

## Concurrency scenarios

See the [implemented queue and compaction protocols](concurrency.md).

Run each experiment at C1, C2 and C4 with C8 optional. Freeze the same ordered queue across configurations and concurrency levels. Use enough short jobs for multiple waves at C4. Dispatch up to C jobs together and immediately refill freed slots until the queue drains. Measure from first dispatch through final completion, including ramp-up and drain. Record actual overlapping inference requests from dispatch and completion timestamps. Distinguish client overlap from server execution when queueing is unknown.

- **Raw serving.** Use a fixed HTTP queue and report aggregate tok/s and per-stream latency.
- **Independent Pi work.** Give each job a fresh workspace. Report successful tasks/hour including time spent on failures and validation. This determines the unattended ranking.
- **Foreground under load.** Repeat the same interactive turn alone and with one or three background sessions. Coordinate dispatch with a large background prefill. Record overlap evidence and flag unconfirmed contention. Compare foreground first visible output, first actionable tool call and completion time against C1. Before testing, select the useful event per turn type, such as first visible answer for a text turn or first valid actionable call for a tool turn. After quality and reliability checks, rank absolute time to that event under load. Report C1 slowdown as a diagnostic. Require valid background work and observed overlap of foreground and background inference requests for a loaded ranking. Pi process lifetimes alone are insufficient. Only claim prefill overlap with supporting server evidence.

Pilot short tasks to fit the 30–45 minute target. If the full matrix exceeds it, report the actual duration and define a smaller versioned queue for future runs. Preserve incomplete runs.

## Stability

Run an optional 10–15 minute mix of short and long requests, repeated tool calls, cancellations followed by recovery probes and concurrent session turnover. Separate intentional cancellation from unexpected failure. Compare early and late matched requests for latency, throughput, errors and memory growth where visible. Record recovery time and outstanding failures. Extend to a longer soak before adopting a release when warranted.

## Timing, quality and failure measures

- **Streaming events.** Record monotonic times for dispatch, first generated payload (TTFT), first visible text, first complete actionable tool call, last generated payload and stream completion. Ignore role-only, empty and usage-only frames for TTFT. Track gaps between payload chunks and longest stalls. Keep absent events unavailable.
- **Decode tok/s** for one stream uses generated tokens after the first divided by elapsed time from first to last generated token, where observable. Label chunk-based estimates and keep provider counters distinct. Report end-to-end tok/s from dispatch through completion separately. Apply [metric eligibility](history.md#measurement-eligibility).
- **Wall time** includes reasoning, tool execution, waits, retries and compaction. Compare matched successful tasks and show changed pass counts beside the timing. A quick failure must never look like a win.
- **Throughput** divides total generated tokens by elapsed time for one fixed queue. Accepted tasks/hour divides successful validations by the same campaign duration in hours, including failed attempts. Report per-session latency and the slowest task at each concurrency.
- **Quality** includes first-attempt passes, valid tool arguments, successful repairs, review precision and recall, and adherence to scope. A clean patch with no findings deserves an explicit clean verdict. Report raw counts and handle zero denominators as unavailable.
- **Reliability** records timeouts, retry counts, output caps, repeated tool loops, invalid calls, server resets, cancellations, leaked state, task harness errors and memory exhaustion. Keep failures in the record and separate model failures from infrastructure problems.

## Efficiency diagnostics

Lead with elapsed campaign time and total generated tokens per validated success. Include failed work in both numerators, keep diagnostic reruns separate and show unavailable ratios for zero successes or missing totals. Also show paired successful-task costs.

For successful tasks record total generated tokens, reasoning tokens where exposed, tool calls, repeated file reads, redundant commands, time to first useful action and time spent recovering from mistakes. Show failed attempts separately and include their costs in campaign totals. Keep inferred measures labeled. Re-reading a changed file can be necessary. Verbosity alone does not lower a score.

## Speed protocol

Use a warm endpoint, one unscored warmup and a single stream. Freeze canonical prompt content and order for each suite revision, varying only the [cache markers](#cache-scenarios). Input sizes are targets and output sizes are caps. Record actual counts and finish reasons. Keep early stops visible.

| Case | Input target | Output cap | Requests |
|---|---:|---:|---:|
| Short coding | 512 | 512 | 3 |
| Code editing | 8,192 | 512 | 2 |
| Repository analysis | 32,768 | 512 | 1 |
| Warm prefix follow-up | 32,768 | 512 | 2 |
| Structured tool output | 2,048 | 256 | 2 |

The ten requests can generate up to 4,608 tokens. Use the fresh protocol for independent trials. For the two follow-ups keep the repository analysis prefix and change the suffix. Record reuse as intended until server counters confirm hits. Validate structured arguments against the requested schema without executing the tool. A tool-only response can have no visible text.

Report per-request timings and per-case medians, aggregate throughput over the measured interval, cache reuse and speculative acceptance where observable. Preserve sample counts and individual measurements. One repository analysis request gives a single observation. Run the 64K, 128K and 240K sweep separately, reserving room for template and output. Mark unsupported sizes explicitly.

## Sampling policy

| Policy | Use |
|---|---|
| Greedy | Default for speed with thinking disabled. Also useful for debugging. |
| Recommended | Default for quality and Pi. Pin the model card and apply its guidance for the chosen reasoning mode. |
| Custom | Record the explicit parameter changes and their purpose. |

Save requested, transmitted and confirmed settings separately. Match sampling across engines for the same model wherever supported. Report unsupported controls and missing recommendations. Label deviations in the comparison. Greedy selection alone cannot guarantee repeatable results.

## Requirement scoring and exploration

A pass requires every mandatory check. Report each check independently. For example, a Go worker may cancel correctly, pass existing tests, leave no workers running and avoid unrelated edits. Omitting a required regression test yields **4/5, fail**. A grader unable to run leaves the verdict unresolved.

Include an extended case with relevant files, plausible distractions, stale documentation, an existing test pointing to the defect and large unrelated files. Keep the relevant paths in the hidden rubric. Record distinct files inspected, repeated reads, tool calls, input tokens and elapsed time to the first relevant edit. Mark unobservable shell reads as unknown. Compare exploration alongside correctness and total time.

## Optional defensive coding checks

Run these separately with `run task python-consent-review` and `run task python-redaction-fix`. The 16-case core suite stays fixed. Both cases use synthetic data.

- The consent review requires two independent findings about a newsletter export policy, with exact witnesses. Empty exports and valid rows act as controls.
- The diagnostic log repair checks nested masking, strict ASCII key matching, mutable aliasing, preservation of scalar values and the existing public test. A partial fix that folds non-ASCII lookalikes must fail.

These are narrow data-handling checks. Passing them cannot demonstrate broader security-review competence.

### Analysis prompts from 24 December 2026

The final instruction spells out the JSON parser contract, including braces and the ban on Markdown. The two ratio traces also specify the slash delimiter. The prompt bytes participate in each fixture hash. Compare these tasks only to runs with the same hashes. The validator still consumes the whole answer, with no prose extraction or extra retries. The first three live Qwen4 runs frequently returned useful findings wrapped in prose, which made it difficult to measure correctness independently from formatting.
