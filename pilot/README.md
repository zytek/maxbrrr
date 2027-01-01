# Direct coding pilot · experimental

Run from the framework root on the Mac. The [working agreement](../docs/v2-plan.md) defines the eight tasks and the [Go design review](../docs/v2-go.md) lists the production requirements. The prototype samples a single hosted route. The existing CLI remains the tool for hardware benchmarks. Neither path starts an inference server.

Use a dedicated running maxbrrr Lima VM with the benchmark login, Linux isolation tools, delegated cpu/memory/pids controllers, eight vCPUs and at least 13 GiB available. The pilot expects Go 1.26.11 linux/arm64 in the guest, SQLite 3.46 and Go 1.26+ on the host. A fresh setup writes a trusted worker and a standard-library build cache in the benchmark user's pilot02 directory. Do not update it while jobs are active. Never compile a submitted program or execute a submitted query on the Mac.

## Calibration without inference

```sh
(cd pilot && go test -race ./... && go vet ./...)
bash pilot/setup.sh
bash pilot/run.sh validate
bash pilot/run.sh audit
bash pilot/run.sh load
```

Validate runs positive and negative controls. Audit runs independent holdouts against the references and optionally saved answers. Load is a diagnostic alternating four and eight simultaneous grades. Do not overlap load with any other VM jobs. Success requires correct grades. Analyze group skew, pressure, failures and absolute slowdown separately. Initial affinity plus a verified CPU quota does not certify exclusive CPUs. No dual-endpoint certification exists yet.

## Explicitly billable

Use the trusted OPENROUTER_API_KEY environment variable with a provider-side spending cap. Never pass a key as an argument or copy it to Lima. Check the balance before each session. The script verifies the catalog against the sibling data checkout and the Featherless BF16 profile. Each invocation is a fresh paid run. The controller adds no retries and enforces no dollar limit. Stop after any unexpected drift.

```sh
bash pilot/hosted.sh screen
bash pilot/hosted.sh core
```

Screen is the direct coding component only. Add the separate 0.1 protocol and raw speed checks for a deployment. Core submits 72 model requests in nine blocks. Only single-line SSE data records with a final stop/length and DONE are supported. A duplicate stop is accepted only with the same reason on an empty usage trailer. First and Visible measure parser observations in seconds, relative to request dispatch. No aligned decode rate is inferred. Blank usage is unknown. A transport error may still be billable.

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

## Confirmation panel and one repair

Use the trusted environment and hosted catalog checks above. Each line is a separate paid command. For confirmation, use `challenge-low` and `challenge` after v3 calibration. Each has 72 trials. Seeds 301–303 replace the two simple canaries with upload repair and optimal packing. The optional command `bash pilot/hosted.sh recover LOW_RUN_ID` requires a complete challenge-low series. It resubmits **only prior model outputs** to the same hosted route for guided repairs, executing two paid high requests per eligible failure. Use it only with your own trusted, private run. It is not a general-purpose archive importer.

The fresh request repeats the task. The guided request includes the prior answer, broad failure class and at most three allowlisted compiler location hints. Both use the original seed plus 1,000. No hidden examples, raw diagnostics or reference solutions enter feedback. For absent source both requests are fresh. Order alternates by block. Run audit and report for each emitted run separately. Account for each policy by adding its repair block times and costs to the entire common low run. Reuse of the same low pass means the policies are paired. Short failure queues can underfill their requested width. Do not compare their throughput in isolation.
