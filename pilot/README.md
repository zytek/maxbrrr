# Direct coding pilot · experimental

Run from the framework root on the Mac. The [working agreement](../docs/v2-plan.md) defines the eight tasks and the [Go design review](../docs/v2-go.md) lists the production requirements. The prototype samples a single hosted route. Use the frozen CLI for historical hardware benchmarks. Neither path starts an inference server.

Use a dedicated running maxbrrr Lima VM with the benchmark login, Linux isolation tools, delegated cpu/memory/pids controllers, eight vCPUs and at least 13 GiB available. The pilot expects Go 1.26.11 linux/arm64 in the guest, SQLite 3.46 and Go 1.26+ on the host. Setup installs trusted sources and a standard-library build cache in a directory identified by the worker digest. Do not update it while jobs are active. Never compile a submitted program or execute a submitted query on the Mac.

## Calibration without inference

```sh
(cd pilot && go test -race ./... && go vet ./...)
bash pilot/setup.sh
bash pilot/run.sh validate
bash pilot/run.sh audit
bash pilot/run.sh load
```

Validate runs positive and negative controls. Audit runs independent holdouts against the references and optionally saved answers. Load is a diagnostic alternating four and eight simultaneous grades. Do not overlap load with any other VM jobs. Success also requires the declared group skew, overlap, p95 and slowdown checks. Inspect resource pressure separately. V3 checks initial affinity and denies changes from the sandbox with a native filter. No dual-endpoint certification exists yet.

## Explicitly billable

Use the trusted OPENROUTER_API_KEY environment variable with a provider-side spending cap. Never pass a key as an argument or copy it to Lima. Check the balance before each session. The Go preflight verifies the pinned public model and Featherless BF16 endpoint. Each invocation is a fresh paid run. The controller adds no retries and enforces no dollar limit. Stop after any unexpected drift.

```sh
bash pilot/hosted.sh screen
bash pilot/hosted.sh core
```

Screen covers three seeds on four tasks and is the direct coding component only. Add the separate 0.1 protocol and raw speed checks for a deployment. Core submits 72 model requests in nine blocks. Only single-line SSE data records with a final stop/length and DONE are supported. A duplicate stop is accepted only with the same reason on an empty usage trailer. First and Visible measure parser observations in seconds, relative to request dispatch. No aligned decode rate is inferred. Blank usage is unknown. A transport error may still be billable.

The private run ID prints to stderr. Under the ignored .local/v2 tree retain manifest, request, provider stream, answer, grade exchange and terminal attempt where available. Incomplete files and skipped work are unresolved. Do not rerun a partial queue under its original ID. Audit saved answers in the original checkout with the same grader, using only the run ID as argument.

```sh
bash pilot/run.sh audit RUN_ID
```

Each emitted audit row lists task, source, audit digest and result. Keep it separate from the primary grade. Do not commit raw output or any contents of the private directory. Review sanitized summaries in the sibling results repository before promotion. Use the original commit to replay a private run if hashes changed.

## Report and performance diagnostic

From the repository root, store private audit evidence and emit the reviewed projection. The report command needs no VM or key. Use fresh paths for each run. Without the audit file holdout outcomes remain pending.

```sh
umask 077
bash pilot/run.sh audit RUN_ID > .local/v2/RUN_ID.audit
(cd pilot && go run . report RUN_ID ../.local/v2/RUN_ID.audit)
```

Run the following optional algorithm experiment only with an idle guest. Omit the argument for reference only. The argument selects an existing passed answer. Verify both primary and audit outcomes before interpreting the timings.

```sh
bash pilot/run.sh profile RUN_ID/201-c1-algorithm.json
```

This stages the trusted profiler, builds each program once inside isolation and exercises 2,000, 20,000 and 80,000 intervals on a sparse timeline. Rows contain span count, trial (discard warm-up 0), implementation (0 reference, 1 candidate) and seconds. Timed runs include workspace staging, fresh sandbox and program startup, JSON I/O and process teardown. Every row must match the independent oracle. Treat small differences as unresolved. These times measure a complete isolated invocation, including a fixed overhead that dominates many small programs.

A separate paid `bash pilot/hosted.sh low` runs the full panel for requested seed 201 at low effort in C4/C2/C1 order, 24 calls total. Do not mix this series with the three-block high run.

## Checking parser overhead

Run from the root, replacing RUN_ID with a saved hosted pilot directory name.

```sh
uv run --offline --frozen python pilot/replay.py .local/v2/RUN_ID
(cd pilot && go run . replay RUN_ID)
```

These commands read completed private HTTP 200 records, with no network. Output contains the local attempt key, trial, seconds, match and diagnostic. Python exercises the established stream parser through a mock HTTP client. Go reads SSE directly from memory. Both consume complete streams at full speed. Compare practical decoder cost and output agreement. Python performs extra protocol and timing validation. This is not a language speed ratio, end-to-end speedup or decode throughput. Missing or disrupted streams require manual classification.

## Matched comparisons and versions

Use `(cd pilot && go run . compare REPORT [REPEAT...])` on your own reviewed projections. Each file must contain all three widths and the same workload. Comparisons reject missing occupancy, duplicate cells, unlike inputs and incompatible repeats. VsSerial lists C1 first, the compared width second. VsOriginal lists the original trial first. Unresolved pairs contribute to neither wins nor losses. Wall and passes/hour retain their time. Tokens and costs include reported counters only. A shorter queue does not prove a reliable deployment.

The first Qwen4 campaign uses typed-v2 and hosted-direct-v2. Use framework commit f6e5fcf to audit or export those private runs. Later typed-v3 code has a different identity and worker. The v3 setup stages by digest and checks the guest and placement before measured work. Run the scripts from a frozen checkout and never edit a launcher or worker during an invocation. The legacy runner should be used separately for established deployment results. A newly measured local baseline must be chosen explicitly.

## Confirmation and recovery

For a paid three-seed challenge, pass `challenge-low` or `challenge` to the hosted script. For a five-seed run select `challenge5-low` or `challenge5` instead. The first three seeds and orders are identical. These modes replace delta and merge with upload repair and optimal packing. Record the three-seed checkpoint before interpreting the extension.

After a complete challenge run, `bash pilot/hosted.sh recover RUN_ID` offers one paid revision per verified failed answer at the same effort and limits. It sends the original user prompt, previous assistant answer and the same final user instruction across tasks. There are no compiler hints, case details, oracle values or reasoning traces. No revision for missing answers, successful tasks or infrastructure incidents. No recursion. Use only a trusted run ID from the same route. Choose the optional `recovery-study` instead of `recover` only for a paired control experiment. That experiment also pays for one independent fresh answer to the original task. The two arms never see each other.

Audit and report each child ID separately. The repair seed is the original plus 1,000. Credit the first valid answer once. Add all second-round time and cost to the common first pass. Measure recovered / eligible and eventual / planned, including unresolved counts. This models one opportunity to revise when a reliable verifier exists. It does not measure autonomous debugging. Short failure queues can underfill their requested width. Do not compare their throughput in isolation.

## Two-client timing diagnostic

Run `bash pilot/run.sh paired` on an otherwise idle VM. The controller alternates solo and simultaneous four-request loopback clients in ten ABBA cycles. The fixture streams a trusted reference over 300–675 ms, staggered by slot. Each slot then performs real isolated grading. Inspect all 240 results, simulated request overlap, spread, grade p95, whole-wave slowdown and group completion medians. A spread over 100 ms fails the diagnostic. Apply the same 2 s p95, 15% slowdown and 10% skew gates as the synchronized grade load. The staggered run models separated arrivals. It cannot certify simultaneous bursts or replace two actual endpoints.

An isolated infrastructure exit leaves the original attempt unresolved. The controller retains a private control grade for the same task and lane, and requires that reference to pass before more work on the lane. If the check fails, the block stops. The projected block duration ends at the last attempt validation, so a trailing diagnostic is outside that interval. Keep the operator wall clock separately.

Use the following offline command with the actual recovery ID. Pass the original and recovery audit files in that order. Run separately for the optional fresh control.

```sh
(cd pilot && go run . policy CHILD_ID PARENT_AUDIT CHILD_AUDIT)
```

The three-seed checkpoint is a subset of the five-seed result. Eventual counts each original cell at most once. EventualAudited requires the selected answer to pass the independent checks too. AddedSeconds includes failed revisions. A missing child leaves no measured time for that cell. For an incomplete queue the sum of recorded intervals is a lower bound. ReportedCost covers ChargedRows only and may exclude billable interruptions.

## Go route admission

From the repository root, `(cd pilot && go build -o ../.local/v2/pilot . && ../.local/v2/pilot inspect)` checks the public catalog without a key or a generation. Allow the built evaluator network access. A temporary executable produced by `go run` may have a different firewall identity. The controller checks again before paid admissions. An advertised quantization or seed parameter does not prove that the backend applied it.

## Direct v4 development path

Direct v4 is under qualification. Use **109b32e** for offline policy joins on retained direct-v3 panels and db470dc for replay of the replacement challenge. Do not copy their task IDs into new history. The v4 workflow uses a Go host and a separate Go guest worker. SQLite calls use the native SQLite library through cgo. Bash and SSH handle staging and connection lifetime. The historical Python CLI remains for v0.1.0.

A paid `bash pilot/hosted.sh campaign challenge-low` runs the matching three-seed quick screen, a 72-request panel and one fixed revision per eligible miss. Use `challenge5-low` for five seeds, or omit `-low` for high. One six-hour monotonic deadline covers the workflow. The screen has a 30-minute outer and a 20-minute coding deadline. Allow 55 seconds to finish a grade and a health check, and shorten a request near a deadline. An interrupted block stays incomplete. Report setup and separate research costs independently. The campaign also runs the six protocol probes and audits its screen, original and revised answers within the deadline.

The last validated offset and the elapsed queue drain are distinct. A private terminal record must verify the drain and controls before comparison. Missing or stopped blocks stay out of comparisons. The ordinary revision command consumes one claim on the parent. Do not remove a claim or reuse a stopped ID. Sparse revision queues retain per-cell failures and incomplete block counts. A static revision is never stacked with the independent fresh control.

Guest toolchain for the staged worker is Go 1.26.11 linux/arm64, GCC 14.2.0, libseccomp and SQLite 3.46.1 development files. Installation pins a separate local artifact manifest under the ignored worker directory. Setup never replaces an existing worker. A stale lane marker after a disconnect stops admission. Check the exact named user scope has stopped and the VM is idle before clearing a stale marker. Never clear a marker during an active run. The profile uses a 10 s build cap inside a 15 s sandbox and a fresh 5 s sandbox per execution. Keep new profile timings separate from v3.

## Rechecking a stored direct-v3 challenge

First use the **109b32e** reader at the original private history root, with the original audit, to regenerate its verified projection. Require a byte-equivalent parsed projection to the archived report. In the new checkout run `bash pilot/run.sh regrade RUN_ID VERIFIED_REPORT`. This offline route accepts a complete original panel and checks each request, prior grade identity, answer, stream and reply digest. Every present answer gets a new primary and holdout grade. No-source outcomes remain absent. The operation creates a separate private history with the parent projection digest and worker identity. It never credits a new generation or replaces the old score. Compare primary and audit decisions independently. No replay of older protocols or revision children through this command.

## Integrated simple screen

Use `bash pilot/hosted.sh simple low` or `simple high` for the paid 30-minute path. The probe stage has five minutes for three short streamed requests and three forced calls to a mock function. No tool is executed. Report successful capped 512-token generation rates separately from early stops. The rate uses reported completion tokens and includes the network, queue and prefill. The forced call checks structured delivery and exact argument types. Neither diagnostic grades coding ability. Coding then runs 12 C1 requests with the named effort, 90 seconds per request and 20 minutes for the stage. Audit all available answers before accepting the screen. The reported clock starts on controller entry. There is no way to promote a partial screen by ignoring a missing stage.

Integrated workflows write private audit, summary and stage timing records in each run directory. The private simple and campaign records link the relevant IDs. Only the allowlisted projections should be considered for review and publication. Keep the parent and child requests, streams, answers and guest records private.

## External-model controls

Run `(cd pilot && go run . bundle CONTROL_ID REPLICATE)` to create a private prompt packet for replicate 1–5, rotated by three tasks each time. Give a fresh model context access only to the packet and the empty answer slots. Request one source file per heading. Do not provide fixtures, tools to execute code, or feedback. Retain the delivery record. Treat an absent submission as missing evidence.

Run `bash pilot/run.sh reference CONTROL_ID` once for isolated grading. It refuses to overwrite a previous evidence directory. Keep source and grade exchanges private. The ten submissions in one packet share a model context. Compare correctness and diagnostic categories only. A replicate index is not a sampling seed and the file-writing session produces no valid endpoint throughput. Never merge those observations with a direct endpoint series.

## Forecasting a schedule from verified panels

```sh
(cd pilot && go run . forecast ORIGINAL_REPORT STATIC_REPORT 60 45 30)
```

Supply hypothetical completion tokens/s **per stream** at C1, C2 and C4. Use matched reviewed direct and revision projections. The command refills the earliest available lane within each block, adds two seconds per response and retains observed grade time. It holds token counts, revision eligibility and per-stream rates fixed through the drain. Unknown lengths use the cap. Over270 counts jobs that would exceed the service allowance. They remain in the modeled duration. Include preflight, screen, offline audits and a reserve in the operating estimate. Sensitivity scenarios cannot certify an engine, predict generated answers or convert a censored run into a full score.

For the optional one-revision metric, after first grading use `(cd pilot && go run . revision-bundle CONTROL_ID)`. Give the resulting CONTROL_ID-rev packet to a fresh session with matching effort. Grade with `bash pilot/run.sh reference CONTROL_ID-rev`. The selection uses verified primary misses only and omits audit details. The second session sees the original prompt, prior source and the fixed revision instruction. Because contexts are shared within a packet this control cannot measure independent per-request retry probabilities.

Use `(cd pilot && go run . reference-report ID1 ID2 ID3 ID4 ID5)` for a completed external series in trial order. The command checks packet rotation, submissions, both saved exchanges, optional revision prompts and eligibility. It prints a projection with fixture digests, case labels and counts. Keep model provenance separately. An incomplete packet needs investigation and remains private. An absent revision packet contributes no recovered passes.

## Shorter panel for calibration

Use `bash pilot/hosted.sh campaign standard-low` for the six-task development panel. Choose `standard5-low` for five seeds or remove `-low` for high effort. It keeps repair, packing, parser, simulation, ledger and lineage. Effort, widths, seeds, token cap, grading, audit and one revision follow the challenge schedule. Only the eight-task challenge includes envelope and window. Never compare their aggregate scores directly. Forecasting a standard run returns only its six-task schedule.

Audit receipts in the current reader have five fields. The final field locates the private holdout exchange directory. Every reference and graded answer must reproduce its recorded verdict from that exchange before publication. Keep the entire private directory with the audit. An older four-field receipt needs its original reader (8591f14 for the initial Go campaign). Alternatively create a new offline audit with a fresh file name and retain both projections separately.

## Checking stability

`compare` preserves primary counts and rates. Use AuditedPerHour, AuditedVsSerial and AuditedVsOriginal for decisions. An unverified primary pass adds no audited credit and makes its pair unresolved. Audited rates keep time spent on unresolved work. For a complete direct-v4 panel with one static revision, run the following against reviewed, verified projections.

```sh
(cd pilot && go run . sensitivity ORIGINAL_REPORT STATIC_REPORT)
```

The two inputs must come from the same experiment. The command checks schedules, tasks, eligibility and occupancy. It cannot authenticate two public files independently. Match their digests to the policy receipt. Each result compares C1 with one width. OnlyFirst counts serial-only wins. OnlySecond counts parallel-only wins. Net subtracts losses from gains after omitting a seed or a task. A sign reversal calls for more trials. Unknown pairs remain explicit. Seconds includes full block drains and the static rows include revision time. AtWidth covers the original panel only. Rates omit setup, probes and offline audits. Never interpret a sparse revision queue as a sustained concurrency test.

## Current deadline policy

Hosted-direct-v5 with direct-recovery-v4 supersedes v4 request shortening. Every coding admission requires its full 90 or 270 seconds plus the final 55-second reserve. New request_timeout, stage_deadline and cancelled statuses distinguish missing evidence from submission runtime timeout. Stopped blocks cannot enter a timing comparison. Use the original commit to read earlier histories. The offline sensitivity command supports both v4 and v5 projections separately.

Run `bash pilot/run.sh mixed` with an idle guest to measure both synchronized grades and staggered simulated endpoints with a mixture of two Go tasks and two SQLite queries per side. The two sides get the same task sequence. The Go pairs alternate every two cycles and finish order rotates. This is a separate workload. It cannot replace a failed homogeneous gate. The command emits both summaries and exits nonzero if either fails.
