# Coding benchmarks from macOS

Use the Mac for plans, job control, private evidence and comparisons. A dedicated Linux guest runs Pi, sends inference requests, executes tools and grades the result. The inference host runs only the separately managed engine and operator monitoring. Never expose a model or change a firewall from an evaluation command.

## Prepare once

From this checkout use `uv sync --frozen` and `uv run spark-eval`. An existing synced environment can also run `.venv/bin/spark-eval`. On a new Mac, `spark-eval runner create` validates the pinned template, creates the VM and starts it. Follow the [guest guide](guest.md) to install its tools and populate the offline dependency cache. For an existing provisioned guest use `runner status` and `runner start`.

Create a private `.local/targets.toml` on the Mac. Replace the sample address with the actual LAN address and use a separate table for each host. Only list server aliases confirmed by discovery.

```toml
[spark]
address = "192.168.1.10"
port = 9001
models = ["qwen3.8-flash-next", "qwen4"]
```

This route uses direct HTTP to a literal RFC 1918 IPv4 address. It carries prompts and replies in cleartext. Use a trusted LAN with operator-controlled access to the selected interface and port. Check the Mac route and the guest's connection separately. The address filter excludes Tailscale's 100.64/10 space, public destinations, hostnames and loopback. It cannot prove the OS route avoids a subnet router. The guest does not receive target SSH keys or controller API credentials. Private captures are disabled on this transport. A profile can have the matching LAN URL or a loopback placeholder with the same port. The controller resolves the actual destination from the registry.

```sh
spark-eval runner doctor --width 1
spark-eval runner doctor --width 2
spark-eval runner doctor --width 4
spark-eval research check -p flash-low
spark-eval inspect --runner lima --target spark -p flash-low
```

Qualify the widths you will actually use, including width 2 for stability. Requalify after a VM reboot, source, fixture, recipe or toolchain change. Full doctor uses real isolated tools, Pi against a mock and both passing and failing grading paths. Before each scored guest job, a quick check repeats the isolation and capacity checks and matches the boot, tool versions and source snapshot to the full check. Inspect performs model discovery without generation. A validation run with `--smoke` bypasses scoring prerequisites and is excluded from selection. Keep the engine under operator control, with its normal memory and GPU guards active.

## Bind the launch

Review the model card, engine build, actual template, quantization, API path, supported efforts, budget behavior, tool handling and sampling before measuring. Pair a named [profile](../profiles/flash-low.toml) with its [review](../research/flash-infernix-82500f47.toml). The review pins the base revision, template digest, sampler except for trial seed, and effort mapping. Flash high maps to xhigh while Qwen4 medium maps to high on these specific templates. A mapped label is a prediction from that review. It does not measure effort. Inspect reported reasoning tokens, tool behavior, limits and service observations separately.

Supply a **fresh** operator JSON snapshot in `.local/launch/` and a sibling TOML wrapper. Read actual values from the operator launch and engine. Never convert profile declarations directly into observed evidence. Keep one stable launch ID per server process. Capture another snapshot for later jobs without changing that ID. A new process gets a new ID.

| JSON field | Evidence |
|---|---|
| `captured_at`, `launch_id`, `url`, `model`, `engine` | Unix seconds within the preceding 900 seconds, public process label, exact LAN API base including /v1, advertised alias, engine label |
| `build`, `weights`, `context`, `cache`, `speculation` | Active revisions, numeric per-request context, cache and draft policies. Include any discovered version or commit fields |
| `reasoning`, `sampling`, `thinking_budget`, `template_sha256` | Resolved mode, policy label, positive configured per-response allowance and SHA-256 of the active template. Raw speed requests off and greedy |
| `adapter` | Use `off` for the base. For a fine-tune require matching profile and review labels, the reviewed and observed `adapter_sha256`, and true `adapter_active` and `all_targets_loaded` from the loader |
| `recipe` | Nonempty JSON object of stable settings. Include engine flags, artifact identity, planned limits and any other controlled dimensions. Exclude timestamps, launch IDs and transient counters. Its canonical digest is compared across repeats |
| Infernix recipe fields | Integer `slots` and `kv_capacity` for the shared pool, nonnegative `host_cache_mib` and `ngram_cache_mib`, labels `kv_format`, `ngram_residency`, `draft_revision` and `artifact_manifest`. Use a manifest digest over the actual weights, tokenizer, template and draft on the intended mount |

Keep launch data free of secrets, paths and raw logs. Once the verified snapshot is saved as `facts.json`, wrap it on the Mac.

```sh
(
  cd .local/launch
  printf 'source="facts.json"\nsource_sha256="%s"\n' "$(shasum -a 256 facts.json | cut -d' ' -f1)" > evidence.toml
)
ssh t-spark 'cd ~/git/local/spark-eval && .venv/bin/spark-eval machine' > .local/spark-hardware.json
```

Use a new server inventory whenever the host changes. The Mac records controller architecture and evaluator revision. The Linux client and inference host are separate in each report. Local `--telemetry` sees guest pressure and any supported endpoint metrics. For server restarts, guard stops, request-level cache, draft and budget evidence, use the [service sidecar](sidecar.md). Imported issues block coding promotion. Absent sidecars leave operations unverified. Inventory and the operator snapshot alone do not prove NFS residency, adapter effects or engine correctness.

## Run one matched experiment

Use the same cache and launch recipe for the two initial trials. Keep the stock harness. Include the same server snapshot and updated evidence on each invocation.

```sh
spark-eval run screen -p flash-low --runner lima --target spark --seed 101 --timeout 300 \
  --evidence .local/launch/evidence.toml --server-spec .local/spark-hardware.json
spark-eval replay RUN_A -p flash-low --dry-run
spark-eval replay RUN_A -p flash-low --runner lima --target spark \
  --evidence .local/launch/evidence.toml --server-spec .local/spark-hardware.json
spark-eval coding compare RUN_A --against RUN_B
spark-eval assessment report RUN_A RUN_B --citations
```

Use the **collected run ID** in place of each placeholder. Rerun the same input on Flash medium after separately checking that launch. For independent repetitions allocate a fresh bundle per pair. Alternate order when possible. A change to an engine, adapter or harness is an intervention. Keep all other dimensions fixed and read the changed dimensions before interpreting speed. [Replay](replay.md) controls benchmark inputs, including random challenges and the Pi output cap. Adaptive requests, model output and cache state can still change. Check first-request hashes and inspect unexplained differences.

Scored Pi launches run a six-step tool and isolation probe after replay validation, before the measurement clock. A missed decision remains visible without filtering the scored sample. A transport failure, leak or contradictory reasoning blocks the workload and leaves an interrupted record. Standalone `agent-probe` measures its own attempts. Discovery, preparation, VM transfer, preflight and collection are outside measured task time. End-to-end cost includes grading and failed attempts. A journey costs one complete four-stage success. No successes means no cost estimate.

| Question | Workload |
|---|---|
| Can the model repair, review a defect, accept clean code and investigate with evidence? | `screen` uses four historical cases. Add `agent-probe` and [tool-decisions](tool-decisions.md) for exact arguments, recovery and stopping |
| How does it behave on the original work? | `full` keeps 16 cases. `parallel-agent` retains the legacy small queue. `mixed-agent --concurrency 2` or `4` interleaves the same 16 jobs across languages and task types. Check measured overlap |
| Does it handle new tasks? | `expansion` adds Go shutdown, TypeScript rename with compatibility, Python atomic import and pagination, a Bash two-defect review and clean Python escaping. The TypeScript migration checks runtime behavior |
| Does a later action undo a fix? | `journey` tracks four changes in a persistent repository, linked Pi history, regressions and handoff. Use `sessions` for cross-session isolation and observed compaction |
| Does the change hold up? | [Coding comparisons and selection](coding.md) cover matched losses, time through grading, sensitivity to a single task, repeated launches and explicit promotion. Keep the six expansion cases separate from the historical suite |

Try `--harness numbered` and `--harness schema` independently on replays. Use the [Pi experiment guide](pi-experiment-plan.md) to check exposure and loader activation. [Requirement breakdowns](assessment.md) and [blind adjudication](adjudication.md) explain strict failures without rewriting the score. For [PR 40](infernix-pr-40-test-plan.md), complete both unchanged pilots and the low/medium control before varying the build. Never claim a PR win from a bundled preset comparison alone.

## Recover a disconnected job

The controller prints a job ID before staging. Keep that ID distinct from the final run ID. A transient systemd user unit owns execution after dispatch. Stopping the Mac CLI can leave the unit running.

```sh
spark-eval runner status --id JOB_ID
spark-eval runner cancel JOB_ID
spark-eval runner collect JOB_ID
```

Cancel sends an interrupt to the evaluator so it can finalize partial results. Wait for a terminal state before collection. Collection checks job, run, snapshot, checksums and private recipe before importing. A second identical collection is safe. A lost unit may lack a finalized result. Retain the guest directory under the benchmark user's `~/jobs/JOB_ID` for inspection. Keep raw workspaces there. Preserve the controller's private `.local/replay` and `.local/runner` data with the selected records. Power down with `runner stop` after completion.

## Selecting reasoning levels

Run `spark-eval research check -p PROFILE` before collecting data. It lists
the sources, aliases and distinct requests for the reviewed build. Review the
card, active template, request parser, tool recovery, sampling and output cap
again whenever they change. The reported allowance comes from the operator.
Verify its application at each cap in engine logs. A small preflight and a
full Pi turn can have different limits. An entire coding job can consume many
turns.

By default the standalone `sweep reasoning` picks each mapped behavior once,
preferring the native name. The reviewed Flash modes are off, low, medium and
xhigh. Qwen4 uses off, low, high and xhigh. Explicit `--levels` preserves requested labels, but standalone scoring sends
the mapped effort. Two alias labels can send the same setting. Launch evidence
attests a single mode. Use separate invocations with a fresh snapshot for
each attested mode. A sweep without a review uses the existing standalone engine
mapping and is exploratory. For scored Pi trials use an individual profile
and fresh launch evidence for each resolved mode, replay the same private
bundle, and compare timeouts, thinking tokens, tools and strict outcomes.
Evaluate off separately with its own reviewed sampler when the card changes
sampling in that mode.

Read probe results by dependency chain. A failed edit prevents the matching
recall from being attempted. The headline denominator remains six planned
steps. `probe_misses_v1` for newly recorded invalid replies separates missing
or multiple calls, a wrong tool, invalid arguments, finish conditions and an
incorrect value in a correctly shaped response. It retains only fixed labels.
Earlier records without these diagnostics cannot identify the exact mistake.
A verified launch can still have capability misses. A passed preflight
cannot guarantee that a later request will reach the server.

## Prompt and schema controls

Pi replay prints which harness will run, including whether the command
inherits it from the source. Omitting `--harness` on an example run repeats
the example. Older records without a harness default to stock. Set
`--expect-harness` to the intended arm on both the dry run and the live
command. A mismatch stops the replay before it schedules a guest job.

```sh
spark-eval replay RUN_EXAMPLE --dry-run --harness stock --expect-harness stock
spark-eval replay RUN_EXAMPLE -p flash-low --runner lima --target spark \
  --harness stock --expect-harness stock \
  --evidence .local/launch/evidence.toml --server-spec .local/spark-hardware.json
```

Reusing a named treatment requires its saved harness digest to match the
current implementation. This also applies to `run --inputs` when repeating
the same treatment. For a changed implementation, restore the pinned
version or start a fresh series. Switching to another arm remains possible
using the same source inputs. Check actual treatment exposure after the run.

Use `--harness example` to append two complete JSON examples to the first
user message sent to the model on review and clean-review jobs. Both use a
fictional unrelated fixture. Compare with `stock` and `schema` on the same
replay inputs, including clean cases. The example changes only the prompt.
Schema requests the review response shape. Both keep the original parser,
tool definitions and strict checks. Require validated treatment exposure and
inspect false positives, missed defects and argument accuracy separately.

For `tool-decisions` and `agent-probe`, reviews may pin a distinct
`probe_thinking_budget` for their 2,048-token responses. The two Infernix
reviews use 1,536 here. A full coding launch still uses the main allowance.
Verify both against the engine journal at the corresponding request caps.
