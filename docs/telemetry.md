# Optional telemetry v1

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
