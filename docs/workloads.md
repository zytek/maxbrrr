# Workloads and scoring

The first five time targets are agreed per already-warm profile, excluding engine startup. The speed matrix and strict scoring rule are agreed. Pilot the remaining subsets to determine what fits. Record over-budget attempts explicitly. Never silently omit the slowest cases.

| Check | Time target | What it answers | Coverage |
|---|---:|---|---|
| Speed | 2–3 min | Did this parameter affect serving? | Warmup followed by [ten measured requests](#speed-protocol) at C1. |
| Quality | 5–10 min | Did easy-to-score behavior break? | A few short repairs, one exact tool-call test, one constrained edit and one clean review control. |
| Agent (Pi) | 20–30 min | Does the agent finish common work sooner? | One review, one investigation and one repair in separate fresh sessions. |
| Parallel | 30–45 min | Does a second or fourth session delay the others? | Same queue of independent tasks at C1, C2 and C4. C8 by request. |
| Extended | 1–2 hours | Can the agent retain constraints and recover after compaction? | Multi-file change with a failing test, intermediate evidence and a final integration check. |
| Upstream | Explicit run | Can a published effect be reproduced? | One pinned subset from [the authors' methods](upstream.md). Keep its original timing and scoring. |

Keep a short fixed-output performance probe separate from naturally stopping coding tasks. Forcing a minimum output or ignoring end tokens is engine-specific. If only one engine supports it, switch both to a shared protocol or label the measurements incompatible.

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
| Cache | Cold unique prefix, deliberately reused prefix and post-compaction session |
| Parallel capacity | Combined KV and recurrent state across active slots, queueing, preemption and memory pressure |

The prepared NInfer and Hibana launchers currently default to **131,072**. Validate 262,144 before using that label. A single large request fitting does not guarantee four full windows fit. Start with short active contexts at the agreed ceiling. Run near-limit verification separately, using a prompt small enough to allow the answer.

Target 262,144 for all supporting profiles. Exercise 1–2K, 8K, 32K and 64K active contexts across routine runs, with 128K and 240K as separate stress cases. Compare 128K and 256K serving ceilings with the same shorter inputs to measure reservation cost. Keep early compaction experiments distinct.

## Cache scenarios

1. Start a task with a unique prefix and record any observed cache hits. Unique content alone cannot prove an empty server cache.
2. Ask a follow-up that reuses the same code and changes the requested operation.
3. Accumulate tool results over several turns. Verify that early facts and instructions survive.
4. Insert work from another session before returning to the first. Verify both continuity and absence of cross-session leakage.

Measure latency, draft acceptance where exposed and answer correctness. Retain a known expected answer even for the warm turns. Keep separate results for post-compaction and uninterrupted sessions.

## Concurrency scenarios

- **Independent work.** Give each Pi instance its own fresh task workspace. Feed the same overall queue to C1, C2 and C4. C8 is optional.
- **Foreground under load.** Compare an interactive task alone and while one or three other agents work. Report the foreground delay separately, especially when another request begins a large prefill. Aggregate throughput alone cannot answer whether Pi still feels responsive.

## Timing, quality and failure measures

- **Decode tok/s** for one stream uses generated tokens after the first divided by elapsed time from first to last generated token, where observable. Label chunk-based estimates and keep provider counters distinct. Report TTFT and first visible content separately.
- **Wall time** includes reasoning, tool execution, waits, retries and compaction. Compare matched successful tasks and show changed pass counts beside the timing. A quick failure must never look like a win.
- **Throughput** divides total generated tokens by elapsed time for one fixed queue. Accepted tasks/hour divides successful validations by the same campaign duration in hours, including failed attempts. Report per-session latency and the slowest task at each concurrency.
- **Quality** includes first-attempt passes, valid tool arguments, successful repairs, review precision and recall, and adherence to scope. A clean patch with no findings deserves an explicit clean verdict. Report raw counts and handle zero denominators as unavailable.
- **Reliability** records timeouts, retry counts, output caps, repeated tool loops, invalid calls, server resets, cancellations, leaked state, task harness errors and memory exhaustion. Keep failures in the record and separate model failures from infrastructure problems.

## Efficiency diagnostics

For successful tasks record total generated tokens, reasoning tokens where exposed, tool calls, repeated file reads, redundant commands, time to first useful action and time spent recovering from mistakes. Show failed attempts separately and include their costs in campaign totals. Keep inferred measures labeled. Re-reading a changed file can be necessary. Verbosity alone does not lower a score.

## Speed protocol

Use a warm endpoint, one unscored warmup and a single stream. Freeze prompt content and order for each suite revision. Input sizes are targets and output sizes are caps. Record actual counts and finish reasons. Keep early stops visible.

| Case | Input target | Output cap | Requests |
|---|---:|---:|---:|
| Short coding | 512 | 512 | 3 |
| Code editing | 8,192 | 512 | 2 |
| Repository analysis | 32,768 | 512 | 1 |
| Warm prefix follow-up | 32,768 | 512 | 2 |
| Structured tool output | 2,048 | 256 | 2 |

The ten requests can generate up to 4,608 tokens. Use distinct deterministic prefixes for independent trials. For the two follow-ups keep the repository analysis prefix and change the suffix. Record reuse as intended until server counters confirm hits. Validate structured arguments against the requested schema without executing the tool. A tool-only response can have no visible text.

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
