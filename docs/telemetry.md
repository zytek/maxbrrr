# Optional telemetry v1

With a separate engine host, use [service sidecars](sidecar.md) for operator observations. Guest host pressure and remote GPU pressure are separate measurements.

Add `--telemetry` to a run to observe an existing endpoint and the evaluator's Linux host. For a local server, add `--service my-engine.service` to track its systemd user unit and cgroup v2. For vLLM or SGLang, add `--engine-log /path/to/active.log` to include periodic statistics appended to a local file. Choose the unit and log belonging to the endpoint. The evaluator cannot verify that association. Neither option starts a service, follows the journal or changes any server settings.

The Markdown report and `machine` fields in the saved run contain selected numeric observations and status flags. URLs, paths, unit names, Prometheus label values, raw logs and server responses stay out of telemetry. Missing fields mean unavailable. A measured zero is recorded explicitly.

## Interpreting a run

Engine snapshots cover the whole monitored interval, including any warmup, other clients and work that finishes inside the interval. Deferred updates after the final snapshot can be missed. Never assign these totals to individual cases or combine them with per-request usage. Polling incurs some load. Keep telemetry settings and other clients consistent when comparing runs.

The monitor reads once at each boundary, then approximately every five seconds between boundaries for engine data and every second for local data. Slow polling extends those intervals. Counters are final minus initial. Fields ending in `_max`, `_min` or `_last` are sampled gauges. No ratio is reported for a missing or zero denominator. Position indices start at zero and are limited to 0–99.

| Engine and read-only route | Speculative accounting | Other evidence where exported |
|---|---|---|
| vLLM `/metrics` | `accepted_per_drafted` uses drafted tokens. Mean acceptance length includes the bonus token, `1 + accepted / draft_rounds`. Per-position acceptance uses drafts at that position. Per-round yield separately uses all rounds. Verified counts are separate. | Prefix hit and query tokens, cached and generated tokens, KV occupancy fraction, queue and running maxima, preemptions, sums of request prefill and decode seconds |
| ninfer `/metrics` | Proposed candidates precede narrowing. Verified tokens are drafts evaluated by the target. Accepted drafts and committed drafts can differ at stops. Per-position acceptance uses attempts at that position. Decode tokens per row-round uses all decode rows, including ordinary decode. | Checkpoint-reused and computed prefill tokens, generation and decode counters, KV page groups, queue, preemptions, accumulated execution exposure by phase |
| Hibana `/get_server_info` | `spec_stats` reports accepted and proposed tokens before stop truncation. Emitted tokens per batch round uses actual emissions, potentially from several rows. | Scheduler prefill and decode tokens, retractions, queue, radix hits and misses, cached token occupancy |
| SGLang `/metrics` | Latest exported acceptance length and rate gauges where enabled. Rounded interval values cannot establish proposed counts or rounds. | Prompt and generation counters, queue, token usage and cache hit gauges where enabled |

A generic profile skips engine queries. Endpoints are resolved beside the profile's trailing `/v1`. Each scrape has a two-second network budget and a 4 MiB uncompressed limit. Redirects and compressed responses are skipped. Use a single-model, single-engine deployment for clear attribution. Duplicate or changing Prometheus series are omitted and flagged as ambiguous.

`engine_status` records the most recent unsuccessful probe or `ok` for uninterrupted coverage. Transport errors and timeouts flag `engine_unreachable`. A changed exported start time or systemd invocation flags a restart. A counter decrease flags a reset. Both invalidate counter deltas for that source, and a unit restart also invalidates engine deltas. A missing response alone cannot establish a crash. Restarts without visible identifiers or decreases and short interruptions between probes may go undetected.

## Periodic logs

The monitor examines complete lines appended between its entry and exit offsets in an existing regular file. It skips detectable replacement, truncation or growth above 4 MiB. Keep the file append-only for the duration. Interval boundaries may straddle the start, and a final partial interval may never print.

For vLLM, the monitor sums printed accepted, drafted and verified counts. It records the latest printed mean acceptance length, per-position rates, prefix hit percentage and throughput. For SGLang, it sums new and cached tokens from prefill batches and records the latest reported acceptance length, acceptance rate and throughput. Queue and occupancy maxima are sampled from printed values. Keep log observations separate from snapshot deltas.

## GB10 and local service pressure

- `host_available_kib_min` is the minimum sampled Linux MemAvailable alongside boundary readings `host_available_kib_before` and `host_available_kib_after` on the evaluator host. On shared-memory systems, report this alongside GPU observations. It includes pressure from unrelated work.
- Peak swap used is in KiB. `pswpin` and `pswpout` count pages. `pgmajfault` and `oom_kill` are system-wide event counts. Memory and I/O pressure stall information uses differences in `some` and `full` totals in microseconds.
- Disk bytes use 512-byte sectors from whole NVMe, sd, vd and MMC devices in `/proc/diskstats`. Partitions and device-mapper layers are excluded.
- `service_sampled_bytes_max` and `service_swap_bytes_max` are sampled cgroup maxima. `service_lifetime_peak_bytes_max` can include work before the run. Service OOM and OOM-kill counts come from `memory.events` when available at both boundaries. The systemd OOM result flag can survive cgroup removal. An inactive state and an unavailable unit query are reported separately.

## Thermals and clocks

With `--telemetry`, sensor version 1 samples the evaluator host at each endpoint of a run and about every two seconds in between. The hottest Linux thermal zone can be a board sensor. NVIDIA GPU temperature is reported separately. Each available GPU has observed utilization and power peaks, SM and memory clock ranges, SM clock range at utilization of at least 80%, and hardware/software thermal slowdown flags when supported. A 1 means a slowdown was sampled. An absent field means unknown. A temporarily low clock can be normal at idle. Compare busy ranges over repeated runs with the same workload.

With `--service`, a bounded local journal query also counts VeloEngine's explicit pacing notices in the run interval. Repeated notices may describe one event. The report calls these out independently of NVIDIA thermal flags. Journal access and sensor polling can miss events. No journal content is archived. On a remote benchmark the local sensors cannot describe the inference device. Sampling adds work, so use the same monitoring policy across comparable runs.

## Standalone memory copy

Run on an otherwise idle machine, with no inference traffic. Choose a buffer much larger than the last-level cache. Use a constant buffer size, thread count and test length for regression checks.

```sh
uv run --offline spark-eval bandwidth --seconds 60 --mib 512
uv run --offline spark-eval bandwidth --cuda --seconds 60 --mib 512
```

The CPU path requires g++ with OpenMP. It defaults to one worker per allowed logical CPU. Set `--threads 1` for a single-thread control. The CUDA path uses nvcc, a native target and the first visible CUDA device. It runs a vector copy kernel on the GPU. Use a single visible GPU for attribution and check the matching nvidia-smi index. Both paths compile the packaged source in temporary storage. Allocate two host buffers and, for CUDA, two more on the GPU. On shared-memory hardware all four buffers use system RAM.

The diagnostic warms up for two windows, then measures consecutive windows of at least one second each. Four copies per batch amortize synchronization. The final buffer must match byte for byte. The sustained rate is total useful bytes read plus written divided by total measured seconds, in decimal GB/s. This excludes initialization, compilation and verification. It describes a streaming copy workload. Cache effects, write allocation, cooling, competing clients and the driver affect the result. Physical bus traffic can differ. The CPU and GPU share bandwidth on GB10, so their independent rates cannot be summed.

Each successful run writes a fresh `diagnostics/<id>.json` with machine and firmware inventory, source fingerprint, compiler, per-window rates and sensor observations near each window boundary. Keep this history separate from model results. Repeated low rates or persistently low clocks during busy windows warrant checking competing work, power and thermal limits and recent firmware or driver changes. A single run cannot diagnose a firmware fault.

## Pi timeouts

`tool_s` sums completed tool calls and can double count concurrent work. On a
deadline with a parsable, untruncated event stream, `timeout_open_tools_v1`
counts starts without a matching end and `timeout_open_tests_v1` counts those
recognized as test commands by Pi telemetry. `timeout_oldest_open_s_v1` is the
age of the oldest such open call at process exit, including any shutdown time.
It cannot prove that the command was executing throughout. Never add it to
wall time. Missing counts mean unknown. These diagnostics leave timing,
grading and the deadline unchanged.

For the timeout diagnostic, the isolated child records a single boolean
before shortening a Bash preview. This recognizes test invocations late in
a long command. It does not parse shell control flow or prove execution.
Truncated historical previews without a visible match leave the count unknown.
The earlier reasoning-after-failure metric continues to use the preview.
