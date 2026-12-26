# macOS support with a Lima Linux runner

This document records the design. Use the [implemented workflow](benchmark-workflow.md) for current commands. The first deployment uses direct LAN HTTP on a private trusted network per the chosen topology. The two-hop SSH route below remains a proposal.

Implementation plan · 26 December 2026 · Starting revision `b30a829`

**Goal** — from a Mac checkout, run an existing spark-eval suite against either SSH-accessible inference machine, inspect the results locally and repeat the same workload after an update. Use one persistent ARM64 Linux VM for Pi, tools, independent grading and all timed HTTP requests. Keep the existing native Linux workflow.

This expands [step 4 of the agentic benchmark plan](agentic-benchmark-plan.md#8-implementation-order-and-definition-of-done). All new commands, files and interfaces below are proposals. The first milestone is an offline, end-to-end Pi repair against a simulated endpoint. That milestone needs neither GPU access nor model downloads.

## 1. Ownership and boundaries

| Component | Responsibilities | Persistent state |
|---|---|---|
| Mac controller | Resolve profiles and authorized targets, manage Lima and SSH, stage inputs, collect evidence, compare runs and promote baselines | Git checkout, plans, canonical history and reports, private evidence and replay bundles |
| Lima guest | Run the existing CLI execution path, trusted Pi bridge, sandboxed tools and separate verifier. Measure elapsed time and runner pressure | Versioned toolchain, locked environments, staged inputs and recoverable run directories |
| Inference target | Serve one already prepared endpoint. Supply identity, launch configuration and service telemetry | Engine installation, logs, service guards and host-local caches |
| NFS share | Supply pinned weights and associated artifacts to the inference targets | Versioned model files, tokenizer, draft model, adapters and sidecars |

The operator manages engines separately over SSH. The evaluator may provision its own runner, probe the chosen endpoint and collect read-only evidence. It never starts, replaces, tunes or stops inference services. The guest needs no NFS mount, GPU runtime, Mac home directory or SSH key for either target.

Keep the Mac usable with the VM powered off for `history`, `compare`, `html`, repeat planning and offline reports. Route live suites, diagnostics and any action that executes a submission to the selected runner. For private capture, let the Mac read the selected Git blobs and run admission checks inside the guest. Keep external judge approval on the Mac. Never fall back to executing a submission on macOS.

## 2. Provision and qualify one reproducible guest

Use Lima's [VZ driver](https://lima-vm.io/docs/config/vmtype/vz/) and [plain mode](https://lima-vm.io/docs/config/plain/). Plain mode keeps SSH and provisioning while disabling automatic host mounts, SSH agent forwarding, dynamic port forwarding, the guest agent and built-in containerd. Choose it at creation. Use [Lima's generated SSH configuration](https://lima-vm.io/docs/usage/ssh/) and the guest's own filesystem for transfers.

### Initial configuration

Start with 8 virtual CPUs, 16 GiB RAM and a 64 GiB guest disk on the 12-core, 48 GiB Mac. This is a starting point for four workers. Verify actual concurrent tool and grading load before qualifying C4. Pin the allocation for comparisons and keep the VM running between trials.

```yaml
minimumLimaVersion: "2.3.1"
vmType: vz
arch: aarch64
plain: true
cpus: 8
memory: 16GiB
disk: 64GiB
base:
  - template:_images/debian-13
```

This example passed `limactl template validate` with Lima 2.3.1. Boot and sandbox compatibility remain untested. For the tracked recipe, resolve the example's image list to a single dated ARM64 image and verified digest. The installed template includes a moving daily fallback. Cache the pinned image or retain an approved archive source. If the image disappears, fail explicitly and qualify a replacement.

**Proposed files** — `ops/lima/runner.yaml`, `ops/lima/provision.sh` and `ops/lima/toolchain.lock`. Make provisioning idempotent and record a digest of all three. Create a dedicated, unprivileged benchmark user with a working systemd user session. Provision dependencies before measurement. Verify the actual SSH login path has the same cgroup delegation as an interactive shell.

- Pin Python 3.12+, uv, Pi, Node with native TypeScript support, Go, Bash, Bubblewrap, systemd, util-linux and GNU coreutils. Start from the [tested tool versions](operations.md#environment-and-isolation). Verify binaries at their effective paths inside Bubblewrap, especially `/usr/bin/pi`, Node, Go and the supervisor's system Python. The shell's PATH alone proves little.
- Use `uv sync --frozen` in a versioned guest environment. Keep the guest environment independent of the Mac's Python installation. Disable installs and background updates during campaigns. Record installed versions and the guest kernel. Pin the cache warmup policy for toolchains.
- Provide explicit create, start, status, doctor and stop actions. Reuse an existing matching guest. Report drift before changing anything. Refuse to overwrite an unrelated instance. Keep deletion and rebuilding explicit and separate from running tests.

### Qualification contract

Implement `runner doctor` using real [sandbox operations](../src/spark_eval/sandbox.py) in a temporary guest workspace. Report each check as passed, failed or unavailable, with a remedy and scope. Retain the report keyed by guest boot, image, installed toolchain and evaluator revision. Recheck mutable prerequisites on every invocation.

| Check | Required evidence |
|---|---|
| Isolation | User and mount namespaces, private tmpfs, Bubblewrap with nested namespace creation disabled, no host network or host files, no inherited credentials or agent socket |
| Resource limits | Verify effective cgroup v2 files for two CPUs, 2 GiB RAM, zero swap and 128 tasks per scope. Check the 64 MiB workspace, 4,096 inodes and 512 MiB temporary area |
| Filesystem | Exercise GNU `mv --exchange --no-copy` on the actual guest workspace filesystem, successful export, rejected unsafe files and preservation of the original on error |
| Execution | Run all four language probes, a mocked Pi tool round trip, independent passing and failing graders, cancellation and descendant cleanup |
| Capacity | Check disk headroom, runner pressure, effective CPU quota and overlap at each requested width. A passing C1 check cannot qualify C4 |
| Connectivity | For a selected live target, verify the tunnel, endpoint, model, observed launch and streaming response. Keep local-only doctor usable offline |

Use [sandbox tests](../tests/test_sandbox.py), [Pi tests](../tests/test_pi.py) and [fixture tests](../tests/test_fixtures.py) as executable specifications. If packaged tools lack a required feature, pin a compatible version or replace the guest image. Never weaken the existing checks. A failed isolation check stops execution. A missing optional sensor suppresses only the claims requiring that data.

## 3. Add a narrow controller and runner interface

**Proposed CLI** — keep `--root` as a Mac-side data root. Add `--runner` and `--target` to execution commands. Existing Linux users retain local defaults. On macOS, explain how to configure a missing runner before any live dispatch. Print the resolved runner, target, workload and intended differences during preflight.

```sh
# Proposed commands, to be implemented
uv run spark-eval runner create lima
uv run spark-eval runner doctor --runner lima
uv run spark-eval inspect --runner lima --target spark -p flash-low
uv run spark-eval run full --runner lima --target spark -p flash-low
uv run spark-eval runner collect JOB_ID
uv run spark-eval replay RUN_ID --runner lima --target second -p flash-other --dry-run
uv run spark-eval compare RUN_ID NEW_RUN_ID
```

The example profiles are placeholders. Replay depends on the [input manifest work](agentic-benchmark-plan.md#4-replay-a-particular-run-after-an-update). The first implementation can run ordinary suites and retain v1's fresh-input behavior. Keep the selected runner, inference target and model profile independent.

1. Extract the common execution path from [cli.py](../src/spark_eval/cli.py) into a callable used by native Linux and a guest entry point. Preserve the existing suite dispatch, timing boundaries, result semantics and exit codes. Keep Typer presentation and runner selection outside that callable.
2. Add a versioned, strictly validated job description. Include a controller job ID, suite, options, expected source and input digests, logical target, permitted deployment overrides and optional parent. Use a fixed remote entry point receiving structured input. Exclude arbitrary commands, shell fragments, credentials and Mac paths. Disallow recursive dispatch from the guest.
3. Implement a small runner interface for qualification, staging, dispatch, status, cancellation and collection. Keep `local` for direct Linux execution. Implement `lima` using SSH plus file transfer. Keep VM lifecycle separate so another SSH-accessible Linux worker could reuse the protocol later. Defer alternate providers and a persistent daemon.
4. Save the private mapping from job ID to guest run ID as soon as the runner allocates it. A dispatch failure before run creation remains a recorded setup failure. Preserve exit 1 results for failed jobs and exit 2 setup diagnostics. Never infer that a failed SSH connection means a benchmark failed or never started.

### Stage a complete, minimal job

Create a private job directory on the guest filesystem. Transfer an allowlisted snapshot of the evaluator source, project metadata and lock, selected profiles, public fixtures, explicitly authorized private inputs and any needed parent records. Use SSH or rsync before the clock starts. Exclude `.git`, `.venv`, `.worktrees`, unrelated history, credentials and other private tasks. Reject links, path traversal, duplicate or colliding names, unexpected executable files and size violations. Verify digests on both sides before running.

[Revision discovery](../src/spark_eval/config.py#L323) currently queries Git inside the installed source. A staged tree may have no Git metadata. Record the Mac commit, snapshot digest and dirty state, then verify the exact bytes used in the guest. Check that the selected Python package comes from that snapshot. Stage parent results explicitly for rechecks because the runner looks up parents under its own root. Never create an extra Git worktree just to stage execution files.

## 4. Reach either inference host without putting its keys in the VM

Use a private Mac registry under `.local/` mapping logical aliases `spark` and `second` to SSH configuration names, loopback service ports, expected model identities, telemetry capabilities and private-fixture permissions. Configure `spark` for `t-spark`. Leave the second target unconfigured until its actual details are known. Validate the selected target before copying private inputs.

The Mac owns two [OpenSSH forwards](https://man.openbsd.org/ssh) for the chosen endpoint. For example, with a server on port 9001, use this path for the duration of a run.

```text
Trusted guest client      Mac loopback         Target loopback
127.0.0.1:19001   ─────►  127.0.0.1:29001  ─►  127.0.0.1:9001
                   -R                       -L
             Mac SSH to guest          Mac SSH to target
```

- First establish the local forward from the Mac to the target. Then establish the reverse forward from the guest to the Mac using the guest SSH configuration. The port numbers are examples. Allocate per-job ports, bind only loopback, verify actual listener addresses and fail if either bind fails. A Mac-only localhost tunnel is insufficient.
- Use verified SSH host identities, no agent forwarding, noninteractive authentication, keepalives and `ExitOnForwardFailure`. Own each process or control socket so teardown cannot kill unrelated sessions. Probe the entire route from the VM. A listening port does not prove that the correct server is reachable.
- Bind any API credential to the trusted runner process through a private channel. Never put it in the job manifest, command arguments, captured environment or sandbox. Retain Pi's existing bounded relay and request validation. Restrict its upstream to the resolved target. Confirm the sandbox cannot contact the guest forward directly.
- [Private task authorization](../src/spark_eval/tasks.py#L105) accepts loopback today. For forwarded endpoints require explicit authorization for the actual host, deployment and private input set. A changed route invalidates approval. Reject a missing or mismatched binding before any private prompt leaves the runner.
- [Runtime evidence](../src/spark_eval/config.py#L244) checks the exact URL. Preserve the original attestation and add a versioned route record connecting the attested server address and service launch to the temporary guest URL. Verify both ends and freshness. Do not edit the evidence file or disable URL matching. Treat temporary ports as transport details when comparing runs.

## 5. Keep timings and history trustworthy

### Measure the job in the guest

Keep the guest's existing monotonic suite clock, including network transit through the forwards. Record controller preparation, staging, tunnel setup, preflight, warmup policy and collection separately. Keep elapsed queue time independent of summed worker times. Use a small pre/post network check to identify unstable conditions. Never subtract a guessed network cost from task latency.

Preserve three machine roles in [inventory](../src/spark_eval/inventory.py) and [telemetry](../src/spark_eval/telemetry.py). Keep the guest as the client for existing reports. Add allowlisted controller and topology metadata plus a fresh serving-host snapshot via `--server-spec`. Display the serving host and runner separately. A guest memory-pressure event, a Pi sandbox OOM and a server guard stop are different incidents. Guest systemd monitoring cannot observe a remote engine. Collect that evidence through a separate read-only target helper or import a timestamped sidecar. Retain missing counters as unknown.

Record the guest boot ID, service launch identity, UTC correlation anchors and clock uncertainty privately. Plain mode disables Lima's host clock synchronization. Check for clock skew before applying freshness rules. Detect Mac sleep, runner suspension, tunnel loss and service restart through heartbeats and elapsed-time gaps. Mark affected measurements ineligible while preserving usable functional evidence.

### Collect exactly once

- Persist job state on both sides. Suggested transitions are `prepared → staged → running → finalized → collected`. Track cancellation, interruption, unreachable runner and collection failure separately. A duplicate dispatch with the same job ID retrieves status. A conflicting digest fails.
- Run the evaluator under a bounded guest supervisor independent of the SSH terminal. Keep resource enforcement inside the existing sandbox. On cancellation stop only the owned job, allow partial export, then collect. If the controller disconnects, reconnect to query status. Lost forwards can interrupt inference. Never transparently regenerate requests or replace missing work with a fresh run.
- Reuse [checkpoints and finalization](../src/spark_eval/history.py#L86). Pull completed files into private staging, verify a result manifest, schema, run ID and source binding, then publish the sanitized JSON and regenerate reports on the Mac. Import matching files idempotently. Quarantine conflicting IDs. Preserve interrupted checkpoints separately and expose incomplete coverage. Reattempt collection without repeating inference.
- Keep traces, patches, task outputs and replay inputs under restricted `.local/` directories compatible with offline regrading and judge previews. Never execute collected files on the Mac. Mark private evidence availability explicitly. Retain guest copies until verified collection or explicit recovery. Use an age/size cleanup preview and protect active jobs and selected baseline bundles.

Version the execution topology independently of task and grader versions. Update comparison, repeat validation and baseline eligibility so a moved runner is always visible. Keep temporary job IDs, forwarded ports and timestamps out of stable dimensions. Read all historical v1 records unchanged.

## 6. Delivery order and release checks

| Increment | Changes | Acceptance test |
|---|---|---|
| 1. Qualify Linux | Guest recipe, lock, provisioner, doctor and documented prerequisites | Create a clean guest, provision twice without drift, reboot, verify the real login and pass isolation and toolchain tests |
| 2. Run one job | Extract shared execution, add job schema, local and Lima runners, stage source and collect results | From the Mac run a simulated Pi repair with a passing and a failing submission. Match native Linux checks, preserved exit codes and private artifact hashes |
| 3. Connect the target | Registry, forwards, scoped private authorization, launch attestation and endpoint preflight | Simulate two hosts sharing a model alias. Reject swapped routes, occupied ports, stale evidence and unauthorized inputs. Verify tool streaming through the whole path |
| 4. Recover safely | Durable job state, supervision, cancel, reconnect, collection retry and cleanup | Disconnect before and after acceptance, interrupt a task, fill staging storage and repeat collection. No duplicate execution or overwritten records |
| 5. Cover the campaign | All suites, capture and regrade, parent and replay staging, runner/target telemetry and comparison rules | Exercise sessions, compaction, C1/C2/C4 queues and a pinned no-op harness variant with fake endpoints. Confirm raw and sanitized data separation |
| 6. Establish references | [Operator guide](operations.md), [machine inventory](systems.md), [telemetry guide](telemetry.md), baseline migration | Two unchanged pilots on the Spark with the same VM and launch recipe. Qualify the other host independently. Record differences and establish new references deliberately |

**Offline checks** — keep ordinary tests independent of Lima, SSH servers and the internet. Use fake subprocesses, temporary histories and simulated endpoints. On macOS run controller, plan, comparison and report tests with no guest available. Put actual Lima boot, forwarding and guest integration tests behind a separate opt-in command. On the qualified guest run `uv run ruff check`, `uv run ruff format --check`, `uv run ty check src` and `uv run pytest`. Require independent review of timing and sandbox changes before merging.

**First live comparison** — follow the [review and preflight policy](agentic-benchmark-plan.md#3-investigate-the-model-and-engine-before-measuring). Keep the same guest, target, cache policy, pinned NFS artifacts and workload across pilots. Verify C1 before increasing concurrency. Record NFS versus locally staged files, concurrent transfers and cold/warm state. Run hosts sequentially first to limit shared-storage contention. Observe transfer and launch cost separately from serving. Compare the old co-located topology descriptively. Moving tools off the Spark changes resource contention and adds network transit. Never promote the December timings automatically.

**Rollback** — stop dispatching to the VM, collect outstanding records, close the controller's forwards and stop the guest. Existing native Linux execution and local reports must continue working. Keep the old image, lock and input bundles until a new runner has passed qualification. No rollback step should alter an inference service.
