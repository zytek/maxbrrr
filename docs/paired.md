# Benchmark Spark and Strix from one Mac

Use `paired` to send two deployments the same workload concurrently. The Mac stages two isolated job directories in one provisioned Lima guest. Separate systemd units handle execution, checkpoints, results and private artifacts. Keep the two engines under operator control. Coordinate the hosts with their users before running.

See the [Qwen4 test plan](qwen4-paired-plan.md) for the reviewed Infernix and Halogen profiles, effort order and readiness checks.

## Configure the targets

Follow [the guest setup](guest.md) and [the LAN and launch workflow](benchmark-workflow.md). Each target must use a distinct private LAN IPv4 address. This is direct, unauthenticated HTTP on a trusted network. Use the actual interface, port and advertised model names in the Mac's private `.local/targets.toml`. These values illustrate the file format.

```toml
[spark]
address = "192.168.1.10"
port = 9001
models = ["qwen4"]

[strix]
address = "192.168.1.11"
port = 8731
models = ["halogen-qwen4-35b-a3b"]
```

Choose the appropriate profiles for the running engines. A profile may use a loopback placeholder with the matching port. Both targets may select the same profile when ports and model aliases agree. The reviewed Halogen and Infernix profiles use loopback placeholders. For an additional local validation profile set the actual context and sampling policy, for example in `profiles/strix-low.toml`.

```toml
engine = "generic"
url = "http://127.0.0.1:8731/v1"
model = "halogen-qwen4-35b-a3b"
context = 262144
reasoning = "low"
policy = "custom"
sampling = {temperature=1.0,top_p=0.95,top_k=20,min_p=0.0,presence_penalty=0.0}
```

A profile declaration alone cannot verify the server's behavior. Check both deployments from the guest with `brrr inspect --runner lima --target TARGET -p PROFILE`. Keep API keys, machine inventories and launch records private. The Lima workflow refuses controller API credentials and private repair captures.

## Run a first pair

Use the project environment on the Mac. Start with an offline local check. Remove `--dry-run` to run a validation pair on the already running engines.

```sh
uv run --frozen brrr paired --suite repository-hard --seed 907 --concurrency 2 \
  --left-target spark --left-profile infernix-qwen4-low \
  --right-target strix --right-profile halogen-qwen4-low --smoke --dry-run
```

The width is per endpoint. Use C1 or C2 for fresh full, expansion, application, application-single, repository-hard and load queues. A pair at C2 reserves all four guest workers. Qualify widths 2 and 4 for that pair. Use one host at a time for C3 and C4.

Each fresh pair generates a shared private input recipe, with separate run IDs. For sampled suites `--seed` requests the same seed on both deployments. Omitting it removes both profile seeds. Seed support and determinism are unverified. For greedy speed measurements omit the seed. For individual tasks and tokenizer-dependent context curves use a previous run as the input source.

Both jobs must stage successfully before either starts. A quick guest capacity and sandbox check runs at the combined worker width even in validation mode. Validation runs remain excluded from promotion.

## Score and repeat

For scored runs, qualify both the per-job and combined widths after each checkout or guest change. Each side needs its own [reviewed profile and fresh launch evidence](benchmark-workflow.md#bind-the-launch). Replace profile names and paths with the actual deployments.

```sh
uv run --frozen brrr runner doctor --width 1
uv run --frozen brrr runner doctor --width 2
uv run --frozen brrr paired --suite repository-hard --seed 101 \
  --left-target spark --left-profile LEFT --left-evidence .local/spark/evidence.toml \
  --right-target strix --right-profile RIGHT --right-evidence .local/strix/evidence.toml \
  --left-server-spec .local/spark/machine.json --right-server-spec .local/strix/machine.json
```

To reuse either collected run's exact recipe on two new deployments, replace `--suite ... --seed ...` with `--inputs RUN_ID`. That mode inherits suite, timeout, seed, harness, trial count and validation status. Retain the source result and private replay bundle. Replaying a two-worker job or running stability requires widths 2 and 4. Larger combined widths exceed this guest's qualification range.

## Read and recover results

The controller prints pair, job and run IDs. It stores a private job list and, when both inputs verify, a comparison under `.local/pairs/PAIR_ID/`. Use `brrr compare LEFT_RUN_ID RIGHT_RUN_ID` for the standard comparison. A task failure still produces a comparison. For quality-v1 graded queues, count each verified success and divide by the entire queue time including failures. A 1 exit code can represent a complete measurement with a missed task. Collect the result and check coverage before advancing. An interrupted or unresolved queue, a missing worker overlap or a service incident cannot establish throughput. Exit codes are 0 for successful jobs, 1 for workload failures and 2 for setup, collection or comparison problems.

If one job loses connectivity the other can finish. No failed job is automatically resubmitted. Interrupting the controller can leave both guest units running. Use the [recovery commands](benchmark-workflow.md#recover-a-disconnected-job) for each job ID. Check `brrr runner status --id JOB_ID` before retrying. Collect any finalized results independently.

The shared guest can introduce CPU, memory, disk and network contention. The overlap estimate uses guest end times and measured durations. It cannot prove simultaneous GPU execution. Review changes in context limits, model, effort, sampling, cache and transport. Input digest mismatches, including unequal effective Pi output caps, suppress the automatic comparison while preserving both results. Keep paired timings separate from solo runs and repeat promising differences sequentially before making a selection.
