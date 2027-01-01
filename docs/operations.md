# Running maxbrrr

For macOS, follow the [Lima operating workflow](benchmark-workflow.md) first. The Linux guest runs the timed workload. A scored guest run requires a qualified width, reviewed profile and fresh operator evidence. Existing local Linux commands without those records remain exploratory.

Run commands from the main checkout. With `uv run brrr --root DIR …` the selected directory supplies profiles and fixtures and receives all results. Use the same checkout to keep grading code pinned. The examples below use the console script from `uv sync --frozen` via `uv run`.

## Comparing 0.1 and 0.2

The `v0.1.0` tags pair evaluator `b0b4a9f757de4bc55a93ffea6c8b78de6af2d9c9` with results `b464686bfd74f27cf3a140943127a1fb54b60db0`. Keep fixes for that series on `release/0.1`. The two `dev/0.2` branches start from those tags. The `v0.2.0` release uses the [Go workflow](../pilot/README.md). The Python workflow below remains available for older records. Each run still needs its own evaluator revision, fixture digest, grading and timing versions.

Use the historical runs for performance estimates, case selection and grader calibration. A saved run can predate the final 0.1 evaluator. Check the original revision for replay. The project lock is part of the hard-task fixture digest, so even a package version bump can change that digest. Document any difference before interpreting a comparison.

After the 0.2 release, benchmark both machines again and explicitly select fresh 0.2 baselines. Retain the original runs, including failures, for historical analysis. The results checkout contains the old data during development. To list only the records present at the freeze, run the following from the evaluator checkout.

```sh
git -C ../maxbrrr-results ls-tree -r --name-only v0.1.0 -- results/
```

## Using a separate data checkout

From `maxbrrr`, clone the private archive once. A new archive starts with no measurements or baselines. Reading history and comparing saved runs need no local inputs.

```sh
gh repo clone zytek/maxbrrr-results ../maxbrrr-results
uv run brrr --root ../maxbrrr-results history
```

For new evaluations the data root also needs the profiles, research and fixtures. In a fresh archive checkout, populate these ignored directories from the same committed revision as the evaluator. This step copies only tracked inputs. Keep local overrides elsewhere and refresh these directories from the matching revision when switching versions.

```sh
git archive HEAD profiles research fixtures | tar -xf - -C ../maxbrrr-results
uv run brrr --root ../maxbrrr-results tasks
```

Pass `--root ../maxbrrr-results` before the command for runs, replay, baselines and review. Private files stay under that root's ignored `.local/`. Explicit file arguments are relative to the working directory. Review sanitized changes with `git -C ../maxbrrr-results status --short` and stage only the intended files.

The Python package and dedicated Lima guest are named `maxbrrr`. Use `brrr` for the CLI and set `MAXBRRR_API_KEY` or `MAXBRRR_PRIVATE_ENDPOINT` only when needed. After upgrading, refresh any shell configuration, install the matching [guest recipe](guest.md) and [browser bundle](application-tasks.md#install-the-optional-browser), and requalify each required width. Run qualification with the same data root you use for measurements.

Before staging, run `uv run --frozen brrr --root ../maxbrrr-results archive check`. It validates results, catalog, recipes and insights offline. Use `archive cite RUN_A RUN_B` to bind a new analysis to saved run digests. Follow the [archive guide](https://github.com/zytek/maxbrrr-results/blob/main/docs/archive.md) for private retention and source attribution. Validation does not replace a sensitive-data review.

## Environment and isolation

Python 3.12+ and uv run the client. Speed and scripted tool tests need no local GPU runtime. Use Linux for the full evaluator. Pi tasks were exercised here with Pi 1.11.0 at `/usr/bin/pi`, Python 3, Bash, Node 26 with native TypeScript support and Go 1.26.11. The sandbox uses Go from `~/.local/share/mise/installs/go/1.26.11` when present, otherwise the system path.

The Pi and grading paths require unprivileged user and mount namespaces, Bubblewrap, a systemd user manager with delegated cgroup v2 controllers, util-linux and GNU mv with atomic exchange support. A failed isolation check stops that task. There is no host fallback. The tested limits are two CPUs, 2 GiB RAM, zero swap and 128 tasks per scope. The private work tree has 64 MiB and 4,096 inodes. Temporary storage has 512 MiB. Transfers accept plain files and directories up to depth 32. Unsafe transfers keep the original workspace. Set up dependencies before the campaign. Sandbox commands have no network for package installation.

A controlled Pi process uses fresh settings, four tools and a private loopback relay. The host supplies the chosen endpoint, model, credentials and sampling policy. The sandbox can reach its own relay. It can submit bounded text chat requests to this model, so treat an endpoint with metered usage accordingly. The bridge checks request counts against Pi events and caps calls at 96 for quality-v1 and 64 for legacy runs. Each upstream SSE stream is limited to 16 MiB. The bridge checks any returned model name, reported completion counts against each request limit, an explicit finish and a final `[DONE]`. Absent usage fields leave the corresponding totals unverified. The user API key stays outside the sandbox. Never put secrets into prompts or fixtures.

Each repair transfers an allowlisted snapshot to a separate verifier. Each candidate command runs in another disposable namespace with only that check's inputs. The verifier retains the expected outcomes. Tests check functional behavior. A candidate can see the individual test driver it executes. Avoid treating this as proof against intentionally deceptive submissions. The TypeScript grader checks behavior and exported names without a full static type checker.

## Select an endpoint

For metered references use the [OpenRouter workflow](openrouter.md). For local profiles, optionally add a public `quantization` label such as `bf16` to the profile and independently to the runtime snapshot if verified. The evaluator preserves disagreements. Leave unknown precision unspecified. A weight revision alone does not establish quantization.

[Machine snapshots](systems.md) record client hardware and software automatically. Use `--server-spec FILE` for the serving machine and `--smoke` for validation.

| Profile | API base | Intended model | Context declaration |
|---|---|---|---:|
| vllm-qwen4 | 127.0.0.1:8000/v1 | qwen4 | 262,144 |
| vllm-qwen4-dec | 127.0.0.1:8000/v1 | qwen4 | 262,144 |
| sglang-radix-dec | 127.0.0.1:8888/v1 | qwen38-radix | 262,144 |
| vllm-ornith-dec | 127.0.0.1:8000/v1 | ornith | 262,144 |
| vllm-ornith | 127.0.0.1:8000/v1 | ornith | 262,144 |
| ninfer-qwen4 | 127.0.0.1:8080/v1 | qwen4-35b-a3b | 131,072 |
| hibana-qwen4 | 127.0.0.1:30008/v1 | auto, requires one advertised model | 131,072 |
| [spark-cu-crown-low, high, xhigh](spark-cu-crown.md) | 127.0.0.1:9003/v1 | nemochonk-nano | 262,144 |

These are intended settings from the local launch plans. Inspect before use, particularly the auto-selected Hibana ID. Override the alias with `--model` or copy the TOML to a new profile for a different build, quantization or context. Keep credentials out of profiles. `MAXBRRR_API_KEY` is optional and is sent to the selected endpoint. Use trusted loopback or HTTPS endpoints.

```bash
uv run brrr inspect --profile ninfer-qwen4
uv run brrr inspect --url http://127.0.0.1:8000/v1 --model qwen4
uv run brrr run speed --profile ninfer-qwen4 --change draft-on
```

Discovery uses the model listing and optional per-engine runtime metadata. NInfer exposes model capacity, cache formats, prefix reuse and speculative backend settings at `/monitor/info`. Hibana exposes the base revision, profile, W3 status, cache formats, draft and acceptance settings at `/get_server_info`. The W3 identity is hashed and a warning is recorded as a fallback conflict. The Hibana Qwen4 profile targets its pinned `7d83fac3` revision. The card field identifies the source of the sampling recommendation. Use `on` or `off` for prefix reuse and `off` or the explicit backend name for speculation when applicable. Aliases alone cannot verify weights. Profile conflicts are visible in saved reports and block trusted promotion. For ad hoc Pi runs, a context window must be available from discovery or a profile. No automatic retry changes context, tools, sampling or the workload. Launch any deliberate fallback as a separate run with `--parent RUN_ID` and a short `--change` label.

Speed and stability request temperature zero and disabled thinking. The December profiles follow the [archived policies](diagnostics.md#sweep-one-variable). Other Qwen4 profiles request high effort for other suites and use thinking parameters from the pinned [RadixArk](https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4/tree/b5e5f103d0413640b83981af5b9cb932fd0e6d53) and [NInfer](https://huggingface.co/neroued/Qwen4-35B-A3B-NInfer/tree/c2c71ee14785204f649d88cf44e292bbbc1ed898) cards. NInfer maps Qwen4 medium to high. Check the effective effort on each engine. For custom experiments set `policy = "custom"` and edit the sampling table. A profile without sampling fields leaves those settings to the provider. The default Pi output cap and compaction reserve are 32,768 tokens. The [quality policy](staged-benchmarks.md#shared-quality-allowance) requires a window of at least 131,072 tokens for Pi.

## Choose a run

Use `uv run brrr run SUITE --profile PROFILE`. The time targets in [workloads](workloads.md) await a live pilot.

| Suite | Coverage |
|---|---|
| `speed` | One unscored warmup, ten C1 requests. A failed warmup leaves the queue unstarted. |
| `single-coding` | Four standalone Python implementations and three longer prompts. |
| `single-repair` | Quick four. Add `-standard`, `-full` or `-variants` for alternative sets. |
| `context-curve` | Two retrievals, one implementation and one repair per active size. |
| `agent-probe` | Six scripted API turns. A and B request data, propose edits and recall their own values. Tool execution is simulated. |
| `full`, `expansion`, `application`, `application-single` | One trial at C1 through C4 with the shared quality budget. See [scheduling strategies](staged-benchmarks.md#choose-a-scheduling-strategy). |
| `parallel-speed`, `parallel-agent`, `foreground` | [Fixed queues and foreground latency](concurrency.md) with `--concurrency 1, 2, 3, 4 or 8` selected individually. |
| `sessions` | Five real Pi invocations. Two sessions read different files, B does unrelated work and both resume from isolated session histories. |
| `task TASK_ID` | One selected task. List IDs with `uv run brrr tasks`. |
| `quality` | Two repairs and a clean Go review. Run agent-probe alongside it for exact tool checks. |
| `agent` | Python defect review, Bash investigation and TypeScript repair. |
| `repairs` | Four original executable repairs, one per language. |
| `full` | All 16 core cases once. |
| `confirmation` | Core cases plus a [pinned regression](../fixtures/repairs/real-maxbrrr-comparison-fix/README.md), at least two trials each. Default 34 attempts per side. |
| `stability` | Default 600 seconds. Cancel on first payload, check recovery, overlap two requests, validate a tool call and repeat. Recovery prompt `ready-v2` explicitly requests READY without punctuation. Earlier runs used an ambiguous period and are kept separate. An invalid reply alone does not establish a service outage. Set `--seconds` to adjust. |

See [diagnostics](diagnostics.md) for sweeps, telemetry, offline importing and regrading. Use `--trials N` for repeated standalone and Pi coding campaigns. `--timeout` applies per generation request or Pi process. Quality runs default to 1,200 s. Use `--original` for the older suite defaults or custom deadlines. Independent grading has a separate time budget. Cold Go builds can take materially longer than the repair. Compare Pi settlement and total validation time separately. Exit codes are 0 for successful completion, 1 for unsuccessful cases or a missing selected reference, and 2 for input or setup errors at command level. Inspect the JSON for per-case setup errors.

For comparisons across server launches, see [repeat schedules, seed overrides and offline reports](repeats.md). Each scheduled run has its own wall time and result ID.

## Interpret results

```bash
uv run brrr history --profile vllm-qwen4
uv run brrr compare A B --save
uv run brrr recheck A B --side candidate
uv run brrr recheck A B --side reference
```

A and B stand for immutable run IDs. Run each recheck only when that side is served. Supply the original URL and model again for ad hoc runs. Diagnostic trials run twice for every matched loss, link to the original and never overwrite confirmation. Compare both diagnostic IDs separately. The command checks recorded configuration and available identity evidence before proceeding. Inspect unverified settings yourself.

- **Speed.** Input targets are approximate. Record actual templated counts. Prefix markers vary across runs. A flag distinguishes follow-ups with under 80% reported prefix reuse from full reuse. Unknown cache counters permit descriptive results only for cache claims. The client times reads before HTTP chunk decoding. Use separate server, client, descriptive and end-to-end columns. The client decode estimate requires distinct reads aligned with payload and completion counts. Estimates cannot establish exact server timing. Rate and raw generation wall-time comparisons require compatible stops and counts within 10%. Independent requests over 20% off target are ineligible. A 180 s speed budget warning is separate from timeouts.
- **Pi.** Times start at Pi launch. Agent tok/s uses total output divided by time to settlement. Startup, first visible answer, actionable call, summed tool time and validation remain distinct. The grader checks individual requirements and strict overall success. Read counts only reflect Pi read events. Shell activity may inspect other files. Structured reviews require exact witnesses. Plausible new findings remain pending for adjudication. Check individual gains and losses before considering total passes.
- **Stability.** Client cancellation and request overlap cannot establish server-side cancellation or simultaneous GPU execution. Early and late measurements are descriptive. The evaluator's local machine snapshot may be unrelated to a remote endpoint.

## Trusted raw-speed references

Promotion is manual. Raw-speed references cover latency, wall time and end-to-end throughput. Client estimates with uncertain buffering and unverified cache effects cannot become trusted decode or cache claims. No coding promotion is implemented. Keep screening and confirmation separate.

Use `--evidence .local/evidence.toml` on a run only when an operator has verified an actual runtime snapshot. The TOML contains `source` (path relative to the TOML) and `source_sha256` for the local JSON file. The JSON must include the exact `url`, `engine`, `model`, and `captured_at` as Unix seconds within the preceding 15 minutes. Supply actual `build`, `weights`, numeric `context`, `cache`, `speculation`, `reasoning` and `sampling` labels. Match any discovered `version`, `commit` or `git_commit`. A reported commit must prefix the build identifier. Use `off` and `greedy` only if verified. The digest checks file integrity. This is operator-attested evidence and cannot independently prove what a server loaded.

```bash
uv run brrr baseline set A
uv run brrr compare B --baseline
uv run brrr baseline set A --engine
uv run brrr compare B --baseline --engine
```

An eligible first reference needs the exact ten-case plan, valid warmup and complete evidence including at least 64 generated tokens on text cases. Replacement additionally requires compatible pairs. Review changes and warnings before choosing a reference. No reference is silently substituted.

## Storage and replay

Version sanitized `results/`, `reports/` and `baselines/` deliberately in the private results repository. Review before sharing. The CLI never commits. Interrupted runs preserve completed, active and pending attempts. After a hard kill check `.local/running/` for the last checkpoint. A stability run keeps the current trial in `RUN_ID.json` and earlier attempts in `RUN_ID.jsonl`. When recovering, deduplicate by case and trial across both files and ignore a torn final line. Finalization writes the full ordinary result before removing these private files. Private traces are reduced event summaries. They can include file names, commands, replies and tool previews. Failed workspaces, patches and logs remain under `.local/tasks/`. Preview `uv run brrr cleanup --days 30 --min-mib 5` and add `--apply` to remove matching completed private campaign directories.

After an engine is available for live measurement, `uv run brrr record --profile PROFILE --kind text` captures a single private parser fixture. Repeat for `reasoning` and `tool`. Recordings contain response data. Keep them private and review any sanitization before sharing. Replay with `uv run brrr replay .local/recordings/ID.json`. Replay checks parser outcomes offline and produces no performance record. Private vLLM text, reasoning and tool captures have been replayed. NInfer and Hibana live captures remain outstanding. The automated tests use synthetic peers.

## Development

```bash
uv run --offline ruff check
uv run --offline ruff format --check
uv run --offline ty check src
uv run --offline pytest -q
```

The slow tests use real language toolchains in isolation. Simulators bind ephemeral loopback ports. No test needs an inference server. See [development rules](../AGENTS.md).


## Optional workflows

| Command | Scope |
|---|---|
| [`capture`](capture.md) | Validate a local Git repair and add a private task. Explicitly select it with `run task`. |
| [`judge`](judge.md) | Preview one blinded submission offline. Only the approved digest authorizes a Codex call. |
| [`upstream run`](upstream.md#run-the-pinned-http-subset) | Contact a running NInfer endpoint for the adapted subset. |
| [`upstream import`](upstream.md#import-native-evidence-offline) | Read a pinned native NInfer point or Hibana scorecard offline. |
| [`html A [B]`](viewer.md) | Produce a standalone local report from saved results. |

## Repeat campaigns and private collections

Use the [campaign procedure](repeats.md#durable-campaigns) for paired experiments. Create, record and status are offline. Only the optional check queries a deployment. Coordinate access first. Read the [uncertainty and failure summaries](repeats.md#interpreting-reliability-v1) alongside the original attempts before promotion. Use [capture-pack](capture.md#private-repair-packs) on a Linux sandbox host for a pinned local collection.

## Repository workloads

Use a full checkout containing the pinned revision in the [repository plan](repository-plan.md). The Mac controller stages a source archive for Python repository jobs. A standalone Linux run can also read that commit directly. Keep the GoAWK source tree intact. No dependency installation happens in the agent sandbox.

```bash
uv run brrr tasks
uv run brrr run task repo-go-match -p PROFILE --seed 907
uv run brrr run repository -p PROFILE --seed 907
uv run brrr replay ORIGINAL_RUN_ID -p OTHER_PROFILE
```

Coordinate each deployment first. Follow the [Lima workflow](benchmark-workflow.md) for target, qualification and launch options. When a reviewed launch is unavailable use `--smoke` for exploratory validation on both sides. Validation runs are excluded from scored repeats and promotion. Always preserve their original status. Replay from the same evaluator revision with the original private bundle. Check fixture digests, frozen inputs and effective budgets before comparing. The four repository jobs stay outside full, confirmation and the historical coding baselines.

For calibration on the provisioned Linux host use `uv run --offline --frozen pytest tests/test_repository.py tests/test_repo_go.py`. A staged guest needs the controller's pinned archive under `.local/repository-v1.tar` in the project directory. Recreate it from a full checkout with `git archive 07673bc489cb00bf3a491d627e4cd1e4046cb9c8 src tests`. The loader checks a canonical digest of the Python members before materializing any path.

## Hard repository workloads

Use a full checkout, a provisioned Linux guest, the project lock including development packages and a system Python matching the virtual environment. Read the [Python](hard-python.md) and [Go](hard-go.md) assignments. Every job requires new regression tests. The harder suite has its own score history. Use the original `repository` suite for earlier comparisons.

On the Mac, use the [paired workflow](paired.md) for two machines. For a single deployment or a debugging run, substitute the configured target and profile below. These examples use exploratory validation. Follow the [launch workflow](benchmark-workflow.md) for scored runs.

```sh
uv run --frozen brrr run repository-hard -p PROFILE --runner lima --target TARGET --seed 907 --smoke
uv run --frozen brrr run task repo-go-fpat -p PROFILE --runner lima --target TARGET --seed 907 --smoke
uv run --frozen brrr failures RUN_ID
uv run --frozen brrr failures LEFT_ID RIGHT_ID --as-json
uv run --frozen brrr compare LEFT_ID RIGHT_ID
```

Look at the implementation and test-quality columns separately. An assertion on the original is expected. On the submitted or reference tree it indicates a failing test. A pass on the original means the tests did not expose a regression. The reference check can reveal assumptions shared by a candidate and its tests. A build or collection failure gives no assertion evidence. A dash means no observation. Review the control and challenge descriptions, expected and actual exit codes, output lengths and budget failures before attributing a cause. The aggregate category summarizes one observation per attempt. It cannot count independent bugs.

Use `reports/RUN_ID.md` for the saved report. The offline failure command and comparisons use sanitized records. No Pi sessions go to a judge. Keep the private trace, patch and bounded grading log under `.local/tasks/RUN_ID/CASE.TRIAL/` for local investigation. The runner can collect these artifacts from the guest. Never execute submitted code on the controller. To calibrate in the provisioned Linux checkout, run `uv run --frozen --offline pytest tests/test_hard.py tests/test_hard_python.py tests/test_hard_go.py tests/test_test_quality.py`. The real compiler and three-way test runs take several minutes.

## Review a run privately

After collecting results, run these offline commands from the same data root.

```sh
uv run --frozen brrr gallery RUN_A RUN_B
uv run --frozen brrr deployment report RUN_A
uv run --frozen brrr matrix RUN_A RUN_B --html .local/configs.html
```

Open the gallery's printed index locally. It lives in a new private directory under `.local/gallery/` and links to one static page per attempt. Keep the entire directory private. It may contain task prompts, generated source, patches, model answers, grader logs, screenshots and failure details. Never open a generated submission as a web page. The gallery renders source as text and displays only saved screenshots. The tool timeline shows relative event times, tool names and errors. It excludes tool arguments, tool output, stderr and reasoning text.

Start at the first failed requirement. Review the [application interactions](application-tasks.md), timing and source. For other tasks compare the patch with the reported test outcome. Check whether a shorter completion used fewer output tokens or tools before crediting decode speed. The [phase definitions](design.md#client-phases-v1) explain overlapping times and missing observations.

Missing artifacts are normal for older or interrupted runs. Answers, patches, submitted pages and screenshots require matching recorded digests. Prompts and grader logs are local context without independent verification. Standalone prompts omit long synthetic prefixes above 16,384 characters. The gallery omits linked files, text and images over 1 MiB and traces over 8 MiB. The timeline is capped at 500 events. Lima gives the original records and diagnostics priority over optional prompts, submitted source and screenshots when collecting a large run. A warning means optional files remain in the private guest job. Preserve the job until review is complete.

For serving-host measurements, use the [deployment export](deployment.md). The [matrix](matrix.md) shows whether the selected runs support a comparison. Neither command changes historical results or promotes a baseline.

## Staged qualification

See the [campaign guide](staged-benchmarks.md) for offline selection, repository C2, matched limits, effective engine checks and recipe disclosures.

## Local Qwen4 baseline

Generate [the full baseline](staged-benchmarks.md) with `uv run brrr plan --stage baseline`. Run the paired qualification prefix first. Record DRY zero on Infernix and inspect the per-suite historical thinking limits before comparing overruns. Keep paired C1 and C2 jobs within four qualified guest workers. C4 occupies the guest alone. For quality-v1 repository-hard and mixed-agent queues, retain measured failures in the wall time. Check completion, overlap, incidents and total passes separately from the workload exit code.

Use `brrr archive card CARD_ID` for current findings and the original source record. Use `brrr archive schema findings` to export the amendment format and `brrr archive cite RUN_ID` to obtain canonical digests. A normal archive check verifies active evidence and cross-references. In a checkout containing the cited Git objects, add `--verify-archived` to verify external run records and archived parents.

When inspecting unified reply limits, check `reply_validation` and per-turn usage evidence. A reported overrun is an invalid comparison. Keep the original result, inspect launch and request evidence, and resolve it before promotion. For hosted timing compare matching `reasoning_stream` versions.

### Reproduce a concurrency diagnostic

Use `brrr run width-study` with an explicit seed, reviewed local target, launch evidence, Lima and concurrency 1 or 2. Use fresh workspaces. Use the same seed and pass `--inputs FIRST_RUN_ID` on subsequent runs at either width, or have the paired controller supply the same private pair entropy throughout. A fresh seed alone does not reproduce the marker. Only this diagnostic contract treats width as the variable. Alternate 1/2/2/1 and 2/1/1/2 blocks by seed. The seed sets an order using a stable digest over the fixture ID and seed. Verify the input hashes before treating results as matched. Record infrastructure failures and repeat disagreements separately. Never silently replace a failed block.

For a fixed-turn control use `uv run --frozen python -m maxbrrr.peer_probe --url http://127.0.0.1:9001/v1 --target FIRST.json --peer PEER.json --seed 301 --mode all --repeats 2` against an approved, idle endpoint. Only literal loopback or private IPv4 LAN targets are accepted. Use only your own private local bodies without credentials. Keep all wire JSON, raw traces, job folders and trial entropy in ignored storage. The replay step deliberately uses a fixed request seed and asks for stream usage. Verify its request digest against the captured body. Do not mix these measurements with normal queue scores.

For the width study only, a review without a known launch allowance may explicitly declare `thinking_budget_source = "request-only"` in the operator snapshot and omit the launch budget. This records the actual request allowance without inventing a historical server default. A pinned launch allowance still requires verification. Treat enforcement as unknown until proven separately.

For C4 comparisons use the [three-width procedure](width-panels.md), with `brrr width plan`, a reviewed endpoint, private input replay and `brrr width report`. Do not change the original two-width study in place. The same credential, wire capture and request-only evidence restrictions apply to all three diagnostic protocols.

### Flash Next on Halogen 0.27.0

Use the versioned `halogen-flash-0270-medium` profile for a first coding panel, `halogen-flash-0270-off` for the greedy throughput control, and separate low and xhigh profiles for effort studies. The launch must match [the Flash Next review](../research/flash-halogen-0270.toml), including its explicit 24,576-token thinking allowance. Confirm the reported default, active template, weights, MTP overlay, cache mode, context, pool and slots before dispatch. The medium setting on this model is distinct from high on Qwen4. The newer Qwen4 review is separate from all 0.24.2 results.

The Halogen v2 Flash Next pack includes a large memory-mapped lookup table. Record whether it lives locally or on a network mount. A warm file cache, prompt cache reuse and KV capacity have different effects. Report startup separately and record missing evidence. The evaluator never selects a launcher or changes server state.

Use a separate run ID for each model and each load level. When only one four-worker guest is available, alternate whole blocks and reserve the guest for a single endpoint during a scored queue. Keep each workload's elapsed seconds and setup time separate. Use the same frozen inputs where compatible. A difference between Strix Flash Next and Spark Qwen4 changes both model and deployment and cannot establish a hardware effect.

For a Pi process error, check the private trace for a relay exception and the
last fully received event. A normal model stop does not prove that the relay,
Pi process and task checks all succeeded. On older snapshots a fatal buffered
stderr lock at interpreter shutdown can follow a response write error. Preserve
that infrastructure error and any new replay independently. Relay diagnostics
now record the exception class without including response bodies.

### Offline review of Go substitutions

A v1 reference assigns to NF even when sub or gsub found no match. The assignment
normalizes the record's spaces. Preserve the v1 run and audit every selected
submission with the same reviewer. Run only inside its original isolated Lima job,
without a competing measured workload. Copy the trusted
[review script](../ops/review_substitution.py) to a temporary file outside
the job. From the job root invoke the following with the original run ID.

```sh
.venv/bin/python -IB "$review_script" "$run_id"
```

The reviewer reads the checked private patch, restores it in a temporary sandbox,
and verifies the regenerated patch hash, v1 checks, result and regression stages.
It also requires the corrected reference to pass the existing functional gates
and two hit and two miss controls. Inspect the emitted JSON before archiving.
Keep the original ID, run digest, reviewer digest and all three outcomes.
Only use rows with reproduced evidence for comparisons. Treat missing patches,
incomplete attempts and unstable replays as unknown. Leave originals untouched.

For the related [hard-task audit](../ops/review_hard_edges.py), use the same
invocation with the other script in the original job. It checks every fields and
occupancy submission plus other failed regression gates, excluding substitutions.
It compares reconstructed v1 checks with saved checks before running additional
probes. Extra probes and the regression breakdown explain sensitivity. They never
supply a replacement score. Missing descendants under failed Go parents can mean
early exit or conditional discovery. Inspect the retained private test before
drawing conclusions. A mixed pytest error stream alone cannot identify its cause.

New hard jobs use grader `repository-hard-v2` under the same queue protocol.
Start a fresh comparison group, verify the grader in the plan and all results,
and requalify the guest after upgrading the evaluator. Keep v1 summaries for
historical comparisons and select new baselines explicitly.
