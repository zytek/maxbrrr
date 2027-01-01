# 0.2 worker setup and research operations

For everyday use see the [operator guide](README.md). These lower-level commands cover provisioning, specialist diagnostics, isolated model controls and historical cohorts.

## Prepare and qualify

Use a frozen checkout and a dedicated running maxbrrr Lima VM with the benchmark login, Linux isolation tools, delegated CPU, memory and PID controllers, eight vCPUs and at least 13 GiB available. Use Go 1.26+ on the host. The guest requires Go 1.26.11 linux/arm64, GCC 14.2.0, libseccomp and SQLite 3.46.1 development files. The setup command stages trusted sources, builds a standard library cache and pins the guest artifacts by digest. It refuses to overwrite a worker. Never run candidate code, queries or builds on the Mac.

Run from the framework root. Run one command at a time on an idle VM. These checks use no inference.

```sh
umask 077
(cd pilot && go test -race ./... && go vet ./...)
bash pilot/setup.sh
bash pilot/run.sh validate
bash pilot/run.sh audit
bash pilot/run.sh positives
bash pilot/run.sh controls
bash pilot/run.sh load
bash pilot/run.sh paired
bash pilot/run.sh mixed
```

- Validate exercises twelve references and at least three intentional defects per task. Audit uses independent fixtures. Controls check compile, runtime, output limits, a forced deadline and a clean subsequent grade.
- Load alternates four and eight synchronized grades in ten ABBA cycles per task. Paired alternates one and two four-stream loopback servers with 300–675 ms arrivals and real grading. Mixed runs both patterns separately for repair + packing and parser + simulation, each with ledger and lineage. Slot assignments rotate and mirror across both groups. Inspect each workload separately.
- Require correct results, overlap, p95 grade time at most 2 s, slowdown at most 15% and group skew at most 10%. The streaming test also requires launch spread at most 100 ms. Check memory pressure and swap. Preserve a red gate even if another workload passes. Hardware comparisons also require real matched solo and simultaneous runs.
- A stale lane marker stops admission. Verify its exact user scope has stopped and the VM is idle before clearing it. Keep failed attempts. When a grade is ambiguous the same lane must pass a reference before accepting new work.

## Run one paid workflow

Keep OPENROUTER_API_KEY in the trusted host environment. Set a provider spending cap. Never pass the key as an argument or copy it to the VM. Each invocation is a new paid run. The controller does not retry or enforce a dollar limit. The Qwen commands check Qwen4 and Featherless BF16 or the explicitly selected CoreWeave BF16 route. The opt-in Nano command checks Mistral 5 Nano and the contributor route, which permits data collection. All disable fallbacks. Advertised precision and accepted seeds are unverified backend properties.

To check the public catalog without a key or a generation run `(cd pilot && go build -o ../.local/v2/pilot . && ../.local/v2/pilot inspect)`. Substitute `inspect-coreweave` to check the alternate Qwen route or `inspect-nano` for `inspect` to check Nano. An ephemeral go run executable may have a different firewall identity.

Choose one command. A campaign already includes its own screen. Protect redirected stdout and stderr as private evidence.

| Command from the repository root | Contents |
|---|---|
| `./brrr run hosted-nano-default` | Mistral 5 Nano, default effort, three-seed standard with screen, C1/C2/C4 and revisions. Allows collection. |
| `bash pilot/hosted.sh simple low` | Three speed and three mock tool calls, then delta, merge, ledger and parser at C1, three seeds each. |
| `bash pilot/hosted.sh campaign standard-low` | Screen plus repair, packing, parser, simulation, ledger and lineage at C1/C2/C4, three seeds, 54 direct tasks and one revision opportunity. |
| `bash pilot/hosted.sh campaign challenge-low` | Add envelope and window as budget stress, 72 direct tasks before revisions. |
| `bash pilot/hosted.sh campaign standard5-low` | Five seeds, 90 direct tasks. The equivalent challenge5-low has 120. |

For high effort use `simple high` or remove the campaign mode's `-low` suffix. Choose the panel, effort and seed count before observing outcomes. Seeds 301–303 are a checkpoint within 301–305. Width order rotates each seed. The two panels have different task mixes and queue occupancy. Keep their timings and scores separate.

**Time budgets.** The controller clock starts at entry after building the controller and establishing the SSH master. Allow 30 minutes for the screen including five minutes of protocol probes and 20 minutes of coding. The direct panel has a three-hour cap and revisions have 90 minutes. A six-hour outer deadline includes the screen and offline audits. Provisioning, build and initial SSH costs are separate. Measure operator wall time too.

Hosted-direct-v7 with direct-recovery-v6 admits a coding request only if the entire 90 s screen or 270 s panel allowance and a 55 s grade and control reserve fit. The service clock starts at HTTP dispatch. Full caps are 12,288 and 24,576 output tokens respectively. Request timeout, stage deadline, peer cancellation and transport errors are unresolved. Submission execution timeout is a different result. Incomplete blocks cannot enter a timing comparison. Never continue under a stopped ID. Retain the original and link a replacement separately.

**Recovery.** Only a resolved primary miss with verified source qualifies. Send the original prompt, previous answer and one [fixed instruction](recovery.go), with the original effort and limits and seed offset 1,000. No hints, test diagnostics or reasoning traces. A revision cannot trigger another. Report recovered / eligible and eventual / planned with all time and missing data. This measures a policy with an external verifier. It does not measure autonomous debugging.

For separate research runs the same panel command without `campaign` runs only the direct stage. After a complete standalone panel use `bash pilot/hosted.sh recover RUN_ID` once. The alternative low-only `recovery-study RUN_ID` also pays for an independent fresh answer for each eligible failure. It consumes the same revision claim. Never stack both on one parent.

## Read and compare

The ignored .local/v2 directory holds private run manifests, requests, streams, submissions, guest exchanges, block receipts, audit files and timing records. Each stage ID prints to stderr. Integrated runs create summary files automatically. Keep the whole directory private. Check the stage links in simple and campaign. Only reviewed allowlisted projections belong in the results repository. Keep missing or interrupted data explicit and choose hardware baselines deliberately.

For a completed v7 campaign run `(cd pilot && go run . campaign-report DIRECT_ID)`. Use the direct panel ID, not the screen or revision ID. This offline reader checks the probe records, campaign links, timing bounds, saved summaries, primary and holdout exchanges and returns one JSON review candidate with the screen, panel, revisions, policy and sensitivity. It makes no network requests and publishes nothing. It cannot independently verify clocks, remote execution, or the cause of an absent response. Keep interrupted evidence and document any coverage gaps separately.

For a separate audit use a fresh unused output path. Keep the fifth audit field and the corresponding holdout directory together. The reader rechecks each grade against its exchange. Each reference must pass. Do not mix audit versions.

```sh
umask 077
set -C
bash pilot/run.sh audit RUN_ID > .local/v2/RUN_ID.audit
(cd pilot && go run . report RUN_ID ../.local/v2/RUN_ID.audit)
(cd pilot && go run . policy CHILD_ID PARENT_AUDIT CHILD_AUDIT)
(cd pilot && go run . compare REPORT)
(cd pilot && go run . sensitivity ORIGINAL_REPORT STATIC_REPORT)
(cd pilot && go run . forecast ORIGINAL_REPORT STATIC_REPORT 60 45 30)
```

- Report without an audit leaves independent grades pending. Policy joins private evidence and prints parent and child projection digests. Check both digests before using two public files together. A partial revision queue can only supply a lower bound on time.
- Compare accepts additional identical-panel repeat files. Use AuditedPerHour, AuditedVsSerial and AuditedVsOriginal for decisions. Primary counts remain diagnostic. Unverified passes contribute no audited credit. Unresolved pairs contribute neither wins nor losses. Keep their time. Reported costs cover only observed counters.
- Sensitivity compares C1 with C2 and C4 before and after revision. OnlyFirst counts serial-only wins. OnlySecond counts parallel-only wins. Net subtracts losses from gains after omitting one seed or task. A sign reversal calls for more trials. Seconds includes full block drains. AtWidth covers the original panel. Sparse revisions can underfill their requested width. Rate denominators omit setup, probes and offline audits.
- Forecast takes hypothetical completion tokens/s per stream at C1, C2 and C4. It refills the earliest available lane, adds 2 s startup per response and retains observed grades, output lengths and revision eligibility. Unknown lengths use the cap. Over270 counts jobs exceeding the service allowance without truncating them. Add setup, screen, audit and operating reserve. It cannot certify hardware.
- Probe rates include prefill, network, queue and reported completion tokens. Report capped 512-token trials separately from early stops. Tool probes validate typed arguments and execute nothing. First and Visible measure parser observations from dispatch. Neither is an aligned GPU decode rate.

## Blind controls and profiling

Use `(cd pilot && go run . bundle CONTROL_ID REPLICATE)` for a rotated twelve-task packet, replicate 1–5. Give a fresh model access only to the packet and answer slots. Request one source file per heading, with no build, test or grader access. Keep the delivery record. Use `bash pilot/run.sh reference CONTROL_ID` once for isolated grading. A missing file is missing evidence.

For a one-time follow-up run `(cd pilot && go run . revision-bundle CONTROL_ID)` after a primary miss. Give CONTROL_ID-rev to a fresh session with matching effort. Grade with `bash pilot/run.sh reference CONTROL_ID-rev`. Use `(cd pilot && go run . reference-report ID1 ID2 ID3 ID4 ID5)` in trial order. The reader verifies both sets of grades and the packets. Twelve tasks share a context. A session number is not a sampling seed. Keep this evidence separate from endpoint timing and throughput.

Use `bash pilot/run.sh profile RUN_ID/301-c1-algorithm.json` on an idle VM after checking both grades. Omit the argument for reference only. The diagnostic builds once and validates 2,000, 20,000 and 80,000 intervals. Each row gives size, trial, implementation (0 reference, 1 candidate) and seconds. Discard warm-up trial 0. Times include a new sandbox, startup, data transfer within the sandbox and teardown. Treat small differences as unresolved.

## Historical readers

Use f6e5fcf for direct-v2, 109b32e for direct-v3 and 8591f14 for the initial direct-v4 workflow with four-field audits. Use 4c69b00 for v4 five-field audit receipts. The superseded Python guest is preserved at 109b32e. Only the historical offline parser comparison uses [replay.py](replay.py). Use `(cd pilot && go run . replay RUN_ID)` for Go stream replay. A transport interruption lacks reproducible read semantics and has no parser match verdict.

To recheck a complete direct-v3 challenge first regenerate and verify the original projection in its frozen checkout. In the new checkout run `bash pilot/run.sh regrade RUN_ID VERIFIED_REPORT`. This offline route checks original requests, answer and reply digests, and runs each present source against the new primary and independent fixtures. It creates a separate history with a parent digest. It cannot change a historical cohort, generate missing answers or replace a baseline.

Typed-v5 includes a large valid upload record and hold-v3 adds an empty-success parser check. The regrade command also accepts a complete direct-v4 panel verified with its original reader and drain records. Store the new assessment alongside the earlier results. Keep the original revision opportunities fixed.


## Current selective replay

For a verified direct-v3 through direct-v7 panel, use the matching frozen checkout and reader to recover the original audited projection. Use the resulting absolute path with `bash pilot/run.sh regrade RUN_ID VERIFIED_REPORT` on an idle VM. The v2 regrade result labels each row as unchanged, regrade, absent or prompt-changed. A changed request cannot establish current capability. A changed primary or holdout identity triggers both grades against the saved source. Keep all regrades separate from the observed cohort, budget and revision queue. For v5 use the frozen 72f05e6 reader. External packet replays must use a fresh directory, identical packet and submission bytes and the original revision opportunities.

Use 962de91 for the v6, recovery-v5 and local-pair-v3 readers. The next measurement uses direct-v7, recovery-v6, campaign-v2 and local-pair-v4. Missing private holdout history forces a fresh isolated assessment of otherwise unchanged source. Contradictions stop replay.
