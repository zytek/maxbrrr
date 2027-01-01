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
