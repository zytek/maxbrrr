# Implementation review · 23 December 2026

Scope covers the M1–M4 runner, the December diagnostics, machine inventory and comparison reports. The independent review used source inspection, installed engine code, simulations and offline tests. The last live pilot predates these fixes.

## What changes a decision

| Risk identified | Decision and implementation |
|---|---|
| An interruption after transport success could preserve an ungraded pass. | Each scorer owns its verdict. An interruption during independent grading leaves an interrupted attempt. |
| A fast result could hide a timeout or excessive tool loop. | Pi time, completion and request budgets count as task failures. Show the failure category in comparisons and allow diagnostic rechecks. Setup, grader and adjudication failures stay unresolved. Confirmed engine or service incidents make the quality conclusion inconclusive. |
| A Pi turn could succeed after the wrong model replied or an incomplete stream was forwarded. | Validate each upstream stream, including summary calls, using the shared SSE parser. Check advertised model, finish, termination, reported cap and cumulative usage. Detect cross-session values even in fragmented reasoning or tool arguments. Missing counters stay unknown. A timeout with only some responses completed leaves aggregate usage unavailable. |
| A tool call could appear actionable before the ID arrived. | Require ID, function type, name and complete JSON object. Later whitespace or repeated identifiers leave the useful time unchanged. First generated payload remains a separate timing. |
| Ordinary comparison tables bypassed load and cache checks. | Keep paired functional outcomes. Withhold timing changes for incompatible observations, including failed prefix seeds and invalid queues. Compare fixed workloads with compatible lengths. On standalone coding tasks, the length of a successful solution is an outcome. |
| Frozen prompts can warm between sweep points. | Preserve the December prompt bytes and warn about unverified reuse. Changing those bytes would break the reproduction contract. The long-prefix sequence already has a fresh revision per trial. |
| Real engine settings could be indistinguishable and Hibana had the wrong base revision. | Use the installed engine metadata schemas, capture only selected fields, check explicit contradictions and pin Hibana separately. Keep the model card revision independent. |
| Long soaks repeatedly serialized every earlier trial and lost GPU memory observations. | Journal completed trials once and checkpoint the active trial. Sample each local NVIDIA GPU again at the end. Preserve the old single-GPU report format when reading old runs. |

## Offline verification

The three saved vLLM Qwen4 streams from the live pilot passed both ordinary replay and the updated Pi response checks. All three lacked cache counters. A synthetic soak wrote 5,000 checkpoints across 500 trials of five attempts. Its active JSON grew from 2,817 to 2,827 bytes. The complete result reached about 1.2 MB. This checks checkpoint growth under a fixed workload. Full campaign memory and final report size still scale with attempt count.

## Compatibility and remaining validation

The raw and scripted tool suites use `sse-read-v2`. Controlled Pi runs carry `bridge=sse-validated-v2`. Compare within the same measurement version. Historical records remain immutable. Re-establish references deliberately before using the new versions for regressions.

Keep the existing isolated grader, restricted Pi tools, private workspaces and manual baseline selection. No new runtime dependency or service is required. The evaluator still trusts a server to identify its model honestly. Missing identity or usage fields cannot verify a model or cap. A reported revision cannot establish the exact loaded file contents.

Before making a deployment recommendation, run small live Pi and raw-speed checks on each actual engine, verify runtime settings and counters, then repeat representative repairs, reviews and compaction trials at the intended concurrency. Confirm a comparison excludes a deliberately invalid run. Keep these checks separate from M5 adapters, M6 reporting and any public export.
