# Compare one, two and four coding agents per endpoint

Choose C1 for a clean speed reference. Test C2 and C4 separately when the decision is whether extra throughput justifies latency, retries and reliability changes. Keep the existing staged campaign intact. These small panels are diagnostics. They cannot qualify another workload or automatically change a baseline.

## Freeze the decision and the deployment

Write down the deployment, suite, effort, seed range, unacceptable regressions, latency deadline and acceptable loss in validated success before looking at outcomes. Capture the evaluator revision, guest snapshot and resources, Pi version and harness, model and tokenizer revisions, quantization, engine build, launch ID, sampling, cache, slots, speculation, reasoning and reply allowances. Use the same reviewed profile and operator launch throughout a series. Do not mix engine upgrades in one report.

The two core panels each cover eight tasks. `width-panel-v1` repeats the diagnostic fixtures. `width-holdout-v1` uses the other eight tasks of the 16-case core, including clean reviews. The latter is held out from the first panel, though historical pilot runs may already include those tasks. Reserve fresh seeds. Only these two core panels set initial modification times of the flat fixture files and workspace directory to 2000-01-01 UTC before starting the agent. This removes a known source of differences in directory listings across fresh Lima extractions. Subsequent edits and shell output remain untouched. Other metadata, parent directories and live clocks can still differ. The older `width-study-v1` contract stays at C1/C2.

```sh
uv run --frozen brrr width plan --suite width-panel --first-seed 401 --count 6
uv run --frozen brrr width plan --suite width-holdout --first-seed 501 --count 6
```

A six-seed series has 36 queues and 288 attempts. Each of the six possible orders of C1, C2, C4 appears once in the first half of a block. Reverse that order for the second half. Each width gets two observations of each case per seed. The seed fixes the ordering. C2 pairs and C4 quartets wait for the slowest member before the next group. This controls peer assignment. A continuously refilled queue can have different timing.

## Transfer to longer tasks

Use separate C1/C2 diagnostics for the four standard repository repairs (width-repository-v1) and six application builds (width-app-v1). These run the existing repository-v1 and application-v2 graders respectively. Keep the approved source archive available and qualify the pinned guest browser before doing this. The application panel runs the Pi agent, with private screenshots and wire snapshots. Both panels preserve their usual workspace handling. A short-panel win does not carry over automatically.

```sh
uv run --frozen brrr width plan --suite width-repository --first-seed 601 --count 2
uv run --frozen brrr width plan --suite width-app --first-seed 701 --count 2
```

These plans alternate 1221 and 2112 across seeds. Each seed has four queues. Compare each deployment on identical inputs, disclose order and any missing blocks, and keep the two graders separate. Observe first-pass correctness, elapsed time including all tools, retry cost, and application interaction failures. Preserve any blocked or ambiguous grades. Multiple trials of a single fixture cannot establish broad software engineering performance.

## Collect

Use an idle local endpoint, the private target registry and an operator-supplied launch snapshot. The evaluator never starts an inference engine. Follow [Lima setup and qualification](operations.md). Qualify all three widths and reserve the guest for one endpoint for the whole series. Do not pair two hosts on the same four-worker guest at C4. Run each block as a fresh job. Do not infer server-side batch membership from HTTP overlap.

Use the first run ID of each seed as the input source for every remaining block of that seed. Follow the actual order printed by the plan. For the first seed these commands illustrate the first two blocks. Supply current operator evidence on each invocation.

```sh
uv run --frozen brrr --root "$RESULTS" run width-panel --runner lima --target "$TARGET" \
  --profile "$PROFILE" --evidence "$EVIDENCE" --server-spec "$SERVER_SPEC" --seed 401 --concurrency 1
uv run --frozen brrr --root "$RESULTS" run width-panel --runner lima --target "$TARGET" \
  --profile "$PROFILE" --evidence "$EVIDENCE" --server-spec "$SERVER_SPEC" --seed 401 --concurrency 2 --inputs "$FIRST_ID"
```

Keep each original attempt. On interruption, preserve the incomplete queue and identify any replacement as a new run. If a launch changes or private inputs are unavailable, start a separate series. Retain the selected run IDs, selection reasons and excluded attempts alongside the report. Never commit private inputs, logs, traces, workspaces, model text or patches.

## Read the evidence

```sh
uv run --frozen brrr width report --archive "$RESULTS" "${RUN_IDS[@]}"
```

Pass explicit IDs for a single deployment and protocol. The offline JSON report uses only sanitized records. It rejects smoke tests, unverified preflights and changes to observed launch settings or stable inventory. Fresh snapshot timestamps and changing utilization are allowed. A verified preflight does not prove that the engine honors a requested thinking cap. Keep request-only budgets distinct from verified launch allowances. The report checks deployment identity, fixture order, input digests and recorded first-request hashes. A seed alone cannot reproduce a prompt. Repeats are ordered by creation time. Missing blocks are reported, and comparisons require two runs of each compared width for a seed. Entirely absent seeds can only be detected by checking the saved plan. A missing first-request hash makes the attempt unresolved. Different recorded initial requests require investigation.

- **Quality.** Keep individual grades. Report within-width disagreement, paired gains and losses, cases that switch in the same direction twice and unresolved attempts. A pending review leaves its peers’ grades intact. The per-width counts preserve individually completed grades even on interrupted or conflicted queues. Exclude such queues from paired contrasts, timing and retry simulation. The run list gives exclusion reasons and unresolved cases. The denominator for the percentage-point change is resolved paired attempts. Repeated matches are dependent. Inspect the reported change after dropping each fixture or each seed. These are sensitivity checks, not confidence intervals. Investigate critical losses before making deployment claims.
- **Speed.** Compare queue wall seconds, aggregate output per wall second and validated successes per hour only on matched valid queue pairs. Both queues drop out of timing if either is invalid. The report lists the exact IDs used. Inspect per-attempt validation latency (nearest-rank p50 and p95 of observed positive durations), missing durations, overlap and the saving after omitting each seed. Partial warm-up success can change cache state even when launch verification succeeds.
- **Retry cost.** The simulated policy assumes a validator identifies failed attempts perfectly and retains successes. It charges the second run's entire fixed group whenever one member failed. A C1 fallback pays for individual retries. Group durations use the slowest validated attempt normalized to measured wall time. Both repeat orders are reported, using only seeds with two valid runs at every requested width. Missing or inconsistent timing leaves the estimate absent. This retrospective estimate omits additional launch overhead. It cannot establish that an agent knows when to retry.
- **Practical guardrails.** Check public output structure, cited source lines, editable scope and executable tests before asking for a second pass. Record the trigger, fresh or resumed context, prompt, fallback effort and budget, extra time, recovered failures and broken passes. Compare with a generic self-check and a fresh attempt. Use new tasks or seeds to test a rule chosen by inspecting failures.

Use [blind adjudication](adjudication.md) for disputed answers. A separate GPT review can classify failure mechanisms and suggest new tests. Save the reviewer version, rubric, evidence references, uncertainty and rationale as a separate annotation. Never overwrite the original grade or give the solver hidden grader feedback. If an issue is confirmed, version the affected scoring or measurement contract and bridge the old and new methods with matched reruns.

## After an update

Repeat the relevant short controls before a full campaign. Compare within-deployment width effects first. For an engine change, replay the previous inputs where compatible and keep both launch records. For a model change preserve workload, allowances and grading, and disclose changed templates and tokenization. A confirmed task-specific change warrants a fresh seed panel and an unaffected control. Do not rerun only failed attempts to replace earlier results. Record observations, sources and applicability in the results repository's model or engine findings. See [research and published practice](concurrency-reliability-research.md).

## Compare two deployments directly

Replay the first deployment's frozen inputs on the other. Compare the same completed blocks at each width. Repeat each option for every selected ID. This example compares two repeats of the same width and seed.

```sh
uv run --frozen brrr width compare --archive "$RESULTS" \
  --reference "$A_FIRST" --reference "$A_SECOND" \
  --candidate "$B_FIRST" --candidate "$B_SECOND"
```

A gain favors the candidate. A positive saving means the candidate finished sooner. The contrast requires matching evaluator, protocol, fixtures, frozen inputs, sampler, harness, effort and budgets. It reports differences in initial request hashes since deployments may require different model IDs or wire fields. Investigate these differences. A matching request hash still cannot establish equal server-side tokenization. Compare the deployment cards for hardware, model, template, cache, precision, draft and runtime differences.

Use the two individual reports to audit all missing or excluded evidence. The contrast lists every selected pair and the smaller subset eligible for timing. When the faster deployment has fewer passes on that subset, the break-even value divides wall seconds saved by the net number of missing successes. This is the average extra time available per net miss before the speed advantage disappears, assuming all are recoverable. It does not measure repair probability or the cost of detecting a wrong answer.

## Budget for every collected queue

Use each width's `collection_cost` (queue-cost-v1) for capacity planning. A 140-second queue that returns seven passes and one unresolved attempt still consumes 140 seconds. It contributes seven observed passes to this descriptive rate. The primary matched timing omits that queue and its counterpart. Check both rates when slow failures could change the decision.

- `observed_s` sums recorded finite positive queue durations. `timing_ineligible_s` identifies the part spent on queues that fail their own timing checks. This does not include good queues that happen to lack an eligible counterpart. Both sums are absent when no usable duration exists.
- `observed_passes_per_hour` divides the individual strict pass count by all selected queue hours, including conflicted queues. It is absent for an empty selection, an unfinished run or a missing duration. Consult the missing-block list and original plan separately. Check excluded seconds and reasons before interpreting the rate. An invalid deployment or incomplete selection can still have a collection cost.
- The clock omits staging, probes, collection and operator delays. Do not treat the rate as a deployment ranking or a forecast for the entire benchmark. Keep timing eligibility, matched inputs and validator retry simulations separate.
