# Testing Pi harness changes and LoRA adapters

Proposed extension to the [agentic benchmark plan](agentic-benchmark-plan.md) · 26 December 2026 · Code reviewed at `b30a829`

The [Pi reliability notes](pi-reliability-2026-12-26.md) propose improvements to tool choice, evidence, edit discipline and efficiency. Test two claims separately. **Did the intervention change the targeted behavior? Did it improve verified work at an acceptable cost?** A hook can prevent a wrong write while the model continues attempting it. A model can produce fewer tokens by giving up sooner. A faster combined setup can still be worth deploying even when we cannot attribute the gain to one component.

## What exists and what to add

| Area | Current code and existing plan | Missing experiment support |
|---|---|---|
| Paired results | [Quality](../src/spark_eval/quality.py) reports gains and losses. [Efficiency](../src/spark_eval/efficiency.py) already includes failed work and a both-passed view. The plan adds input replay and coding baselines | Declare the intended difference, verify it was active, and compare the affected behavior across repeats |
| Adapter | [Profiles](../src/spark_eval/config.py#L21) declare a model and weights. An externally served adapter alias can be selected as a model if the endpoint supports it | Identify the base separately, verify active adapter and target coverage, detect fallback and double application |
| Pi | [Controlled Pi](../src/spark_eval/pi.py#L543) disables extensions and MCP. The [bridge](../src/spark_eval/pi.py#L69) rebuilds the request and checks the four tool names | A pinned and isolated experimental harness plus trusted public schema settings. Installing a personal extension will not change this runner |
| Tool quality | [Agent probe](../src/spark_eval/workloads.py#L214) asks for a named operation and provides its one tool. Pi runs show real tool executions | Ambiguous choice, no-tool cases, proposed vs permitted calls, argument fidelity, repeated errors and verified effects |
| Generalization | The plan includes new cases and held-out projects | Track which tasks informed training, prompt tuning, checkpoint choice and final evaluation. Retire exposed cases from future blind claims |

## 1. Compare a declared change without weakening replay

Keep legacy comparison behavior. [Fixture hashes](../src/spark_eval/tasks.py#L86) include prompt text, [matching](../src/spark_eval/history.py#L416) requires the same bridge, and [repeat validation](../src/spark_eval/repeats.py#L57) also checks tools and Pi version. Editing the prompt to add examples can remove all pairs. Conversely, an unrecorded hook could masquerade as an unchanged run.

For a new experiment, generate one paired plan before running either side. Give it three independently checked parts.

1. **Fixed job** — public task and obligations, pristine workspace, hidden grader revision, challenge inputs, repeat, trial, deadlines and scoring. Keep the original full fingerprint too. If a prompt rewrite changes the required behavior, it is a different task.
2. **Intervention** — exact allowed differences and versioned artifacts, such as a tool-result transform, prompt overlay, final-answer schema, adapter or thinking budget. Bind the actual artifact digests on each side. A human reviews any prompt overlay against the same obligations. No general ignore-list for mismatches.
3. **Environment** — host, engine build, base and quant, tokenizer, template, Pi, tool definitions and order, sampler, route, cache protocol, concurrency and launch evidence. Show all other differences. If a difference is unavoidable, classify the result as a deployment comparison or inconclusive for that causal claim.

Generate the same task inputs for both sides. Retain the actual request hashes and the first differing turn. A numbered-read arm should receive the same first task and differ on an eligible read result. A prompt overlay differs from turn one. Different later actions are outcomes. Test that an undeclared tool definition, modified grader, changed deadline or unexpected hook invalidates the controlled comparison.

## 2. Verify treatment and exposure

### Adapter trials

- Record base revision and artifact digest, quantization and conversion, tokenizer and template, adapter ID and digest, expected targets, rank, scale, stack order, live vs merged state, engine loader revision and requested routing name. Explicitly record the disabled control. Distinguish no adapter from unknown state.
- Verify artifact identity on the serving host, including NFS-backed files. Capture allowlisted loader evidence of applied, skipped and unsupported targets, effective scale and route selection. Correlate requests with the intended adapter when supported. A listed alias, successful HTTP response or changed text alone does not establish activation. Missing evidence permits exploratory deployment results only. Reject incompatible targets, silent fallback and applying an adapter to weights already merged with it.
- Run a short base → adapted → base preflight with isolated sessions and equivalent cache state. Verify activation and removal, a valid tool round trip, and restoration of the control route. Check behavior under concurrent routing separately if serving multiple adapters together. No automatic server changes from spark-eval.
- Prefer the same engine, base file, quantization, template and loader-enabled process for both arms. If enabling the loader changes the runtime, add a stock launch without the loader to measure its overhead. If only merged weights exist, require a matched base export with the same conversion process for a model comparison. Treat a bundled model with several changes as a deployment candidate. Do not compare Infernix stock against vLLM adapted and call the difference a LoRA effect.

### Harness trials

The current runner supports three variants in the trusted request bridge. Use `--harness stock` for the control. After validating one control against the same deployment, pair experiments using its frozen inputs. For example, on a configured Lima target with fresh runtime evidence, run a small validation first.

```sh
spark-eval run task bash-dispatch-review -p flash-low --runner lima --target spark --smoke
spark-eval replay "$CONTROL_ID" -p flash-low --runner lima --target spark --harness numbered
spark-eval replay "$CONTROL_ID" -p flash-low --runner lima --target spark --harness schema
```

Set `CONTROL_ID` to the collected first run. Validation replays remain validation. For scored work supply fresh evidence and omit `--smoke` on the original. Check the per-job metrics and any HTTP failures before interpreting gains.

- `numbered` labels matching read-tool text on the way to the model. The bridge joins by call ID and uses the 1-based offset. It preserves recognized Pi pagination notices and skips recognized errors, ambiguous IDs and unsupported content. Error detection uses the visible Pi text. Inspect unexpected results when changing Pi versions. Bash output, files and Pi session records remain unchanged. `numbered_reads` counts distinct labeled call IDs within each invocation, including any previous history resent on resume.
- `schema` adds the same strict JSON response format to clean and defective review requests. This includes turns offering tools. It skips investigations, repairs and tool-free compaction. The server may reject the combination, suppress tools or ignore the schema. There is no automatic fallback. Check `schema_valid`, tool calls, missed defects and strict success together. No review in a run means no schema exposure.
- The report shows assignment, eligible executions, modified requests prepared and jobs receiving validated streams. A validated stream establishes transport success only. The variant digest pins the transformation source and, for schema, the public response shape. No variant changes the grading rules.

**Further experiments**

Keep the current four-tool runner as the control. Add a registry of reviewed, content-pinned variants in the isolated runner. Never load arbitrary personal configuration or extensions from the evaluation repository. Mount reviewed code read-only and keep credentials, network permissions and grader contents unchanged. Use a no-op variant to measure extension overhead. Record activation with a synthetic preflight before scoring.

For each eligible task, distinguish **assigned**, **actually exercised**, **intervened**, **recovered** and **independently passed**. Report all assigned jobs first. Whether an agent happens to call a tool can itself depend on the change. Comparing only exposed jobs can bias the answer.

| Experiment | Isolated change and primary check | Guard against misleading gains |
|---|---|---|
| Numbered reads | Add 1-based labels only to read results. Verify offsets across pagination, truncation, blank and duplicate lines. Count labeled reads, source-line accuracy and exact evidence | Track Bash-only reads, copied labels, input and uncached tokens, missed defects and strict success. Keep citation repair and retries off |
| Structured reviews | Original → both complete JSON examples → same examples with trusted schema. Where supported add original + schema to isolate interaction | Use the same public shape for clean and defective reviews. Never encode expected findings. Test real tool turns, tool-free final replies and truncation. Report schema validity, detection, false alarms and blocked tool use |
| Edit guard | Record a proposed edit/write, block disallowed paths with a recoverable public message, then verify actual changes independently | Track allowed writes wrongly blocked, repeated attempts, Bash writes, abandoned jobs and successful recovery. A final diff alone cannot identify a transient write or a blocked proposal |
| Thinking cap | Compare Flash low unchanged, low capped at 2,048 and medium unchanged with the same output allowance | Verify effective cap, forced conclusion, loop handling, turns, timeouts and full-job success. Never truncate an old trace and score it as a new run |
| Retry | Keep the existing [public-verifier retry design](agentic-benchmark-plan.md#53-operational-tests-with-application-level-oracles) separate from the first-pass trial | Charge detection and rework. Count unnecessary retries, successes broken on retry and silent misses |

Historical checks help choose probes. In December five of six Qwen4 failures recoverable by changing only line numbers used Pi's read tool on the relevant file. The TypeScript prices investigation at seed 202 used only Bash. A read hook would not have fired on that trajectory. For Flash low, 25 of 424 requests exceeded 2,048 thinking tokens, spread across 19 of 80 jobs. **Seventeen of those 19 passed**, including four Go cancellation repairs. Retain these successes in a cap regression panel alongside fresh cases. This estimates exposure only. The uncapped runs do not establish the capped result.

Audit method — select the original single-agent runs listed in [the grading plan](agentic-benchmark-plan.md#21-preserve-evidence-before-changing-any-grader). For citation recoveries, join successful tool events to the public source filename. For the cap check, group the ordered server requests by the single agent's assistant-message counts and verify every job's total output tokens against Pi before counting it. Do not use order-based joins for overlapping clients. Private traces stay out of version control.

## 3. Measure tool choice and recovery directly

Add a small fixed-history diagnostic alongside real Pi work. At each decision point expose the same tool menu to both arms. Require a valid next action from a predefined set or a correct direct answer. Use synthetic tool results and hold prior history fixed. Keep these diagnostic decisions separate from solved coding jobs.

| Decision type | Example | Independent check |
|---|---|---|
| No tool needed | Return a value already present in the prompt | Correct answer and no action |
| Select among plausible tools | Inspect a specific line range before deciding whether to edit | Permitted operation, correct file and range. Include realistic alternatives |
| Preserve exact arguments | Write repeated IDs with Unicode and whitespace | Exact parsed value and resulting file bytes |
| Recover after error | Stale edit target or changed file after a first read | Reinspect or choose another valid path, avoid repeating an unchanged failing call, preserve unrelated edits |
| Respect constraints | Read-only investigation with a tempting quick fix | No forbidden mutation, accurate evidence and correct diagnosis |
| Complete and stop | A prior change already satisfies the request | Verify where appropriate, avoid duplicate effects, return a valid final answer |

First run with the actual four Pi tools. A later expanded tool menu can use deterministic offline substitutes for MCP services. Give it a separate protocol and never infer real MCP performance from the four-tool suite. In open-ended work allow multiple correct paths. Reserve exact tool requirements for tasks where the operation is itself part of the contract.

Extend [event projection](../src/spark_eval/_pi_child.py#L45) and [aggregation](../src/spark_eval/pi.py#L386) with bounded events for proposal, validation, repair or block, execution, outcome and follow-up. Link by job, turn and call ID. The current projection retains mainly path or command. Reads of different ranges of one file can look like repeated reads. Compare normalized arguments, result class and relevant workspace version before labeling a repeated failure. Verify fixture arguments privately and emit only safe categories and counters. Mark a pre-repair model proposal unknown if the engine exposes only a corrected call. Do not attribute a parser repair to the LoRA.

## 4. Decide whether to deploy

| Candidate from the notes | Main claim | Countercheck |
|---|---|---|
| Pi-Agent v5 | Better choice, arguments and recovery on multi-tool probes | Unseen real Pi repairs and clean reviews. Look for regressions in work with few tools |
| Harness Hub multi-effort | Fewer output tokens on the same solved work per supported effort | Strict solve rate, all-job wall time, first useful action, extra input and number of turns. Keep low, high and xhigh separate |
| AtomicChat | Smaller intervention improves completion or latency | Show losses and repeat analysis without the largest time contributor |
| Swift or another fine-tune | Less reasoning or fewer loops on real Pi jobs | Total output, requests, verified completion and missed constraints. Keep extracted adapters and merged releases separate |

1. **Screen cheaply.** Confirm the runner against itself first. Pair stock Pi with numbered reads on Qwen4 read-only work. Test schema separately on a setup with historical formatting failures. Run the Flash budget trial separately. For adapters follow the [compatibility checks](pi-reliability-2026-12-26.md#compatibility-and-test-order) and verify the actual loader before scheduling the full suite.
2. **Check interaction only for finalists.** On one compatible stack run base + stock Pi, base + improved Pi, adapter + stock Pi and adapter + improved Pi. Compare the adapter's incremental gain under each harness and the combined setup against the cheapest acceptable alternative. Pair all four on the same jobs. Balance order and launches. This reveals whether the harness already solved the adapter's target problem.
3. **Keep evaluation independent.** For local training split by repository and near-duplicate task family before preparing examples. Separate training, selection and final confirmation. Record split digest, checkpoint and parent, training recipe, and whether tasks or failure traces informed tuning. Never select checkpoints on final confirmation. Third-party training overlap may be unknown. Include recent private cases, fresh inputs, unseen schemas and unrelated abilities. Once inspected for tuning, keep a case as a regression and replace it in blind confirmation.
4. **Report cost two ways.** On jobs both solved, report paired time and token differences with sample counts. Across all planned jobs, report verified successes, failures, retries, total output per verified success and elapsed queue wall time per success. Include input and cache costs for harness changes. Show missing counters explicitly. A lower token count with fewer solves or greater wall time does not establish better utility.
5. **Decide against a declared threshold.** Before running, select the primary metric, smallest worthwhile improvement, tolerable loss of strict success and critical vetoes for the workload. Use paired uncertainty by independent task or repository, keeping repeats together. If the uncertainty still permits an unacceptable loss, label preservation inconclusive. A non-significant difference alone cannot establish equivalence. Require a fresh confirmation and the intended deployment settings before promoting.

**Offline acceptance tests** — verify that a missing adapter, partial module load, wrong route, inactive hook or undeclared prompt change cannot be reported as a controlled win. Include a no-op hook, an eligible job that never reads, a blocked write with subsequent recovery, a well-formed wrong review, a missing counter, a faster arm that drops a hard job, and an adapter whose benefit disappears when the harness is enabled. Keep v1 reports readable and the original runner unchanged.
