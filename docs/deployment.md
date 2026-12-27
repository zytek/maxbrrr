# Memory and deployment assessment

For each run, check how much memory the serving machine had left at its busiest
sample, whether it swapped or stalled, and whether a load or workload incident
occurred. Use the same input plan on each machine. Keep cold load and warmup
separate from timed workload performance.

```sh
uv run spark-eval deployment report RUN_ID
uv run spark-eval deployment import RUN_ID .local/operator/deployment.json --as-json
uv run spark-eval deployment report RUN_ID --as-json
```

All commands are offline. Report works on existing results, including those
without operator data. It also checks any [service sidecar](sidecar.md). Import
requires a run with a [bound launch](benchmark-workflow.md#bind-the-launch).
It stores a private, normalized copy and a digest of the complete result in
`.local/deployments/RUN_ID.json` once. Each read checks that binding. Preserve
the original result, including failures. No score, timing, eligibility or baseline
changes. Exit 0 means the assessment ran, even for an incident. Exit 2 means an
invalid input, mismatched identity, unavailable result or duplicate import.

## Capture on the serving machine

The operator starts collection independently of spark-eval. Record baseline
memory before engine startup, the highest observed use while loading, and
steady use after warmup. During the run, sample Linux MemAvailable at least
once a second if possible. Save the largest swap occupancy and the deltas of
pswpin, pswpout, full memory PSI total and oom_kill over the run. Omit a delta
when its counter reset. Use the same UTC clock as the evaluator or record an
upper bound on skew. Trim samples to the saved run's interval.

Use this synthetic v1 export as a template. Copy `run` from the saved ID,
`launch_id` from evidence and both timestamps verbatim from the result.
These four fields, `version` and `host` are required. Supply only observed
values for other fields, apart from the optional, explicitly labeled estimate.
Keep URLs, credentials, raw logs, command lines and paths out. Public summaries
may include the two short operator labels `quantization` and `backend`.

```json
{
  "version": 1,
  "run": "simulated",
  "launch_id": "pilot01",
  "created": "1970-01-01T00:00:10Z",
  "ended": "1970-01-01T00:00:20Z",
  "host": "server",
  "ram_mib": 16384,
  "model_mib": 7000,
  "quantization": "Q4_K_M",
  "backend": "cuda",
  "idle_mib": 128,
  "load_peak_mib": 10240,
  "steady_mib": 8000,
  "kv_mib": 1024,
  "load_s": 12.5,
  "warmup_s": 0.1,
  "clock_error_ms": 50,
  "samples": [
    {"utc_ms": 10100, "available_mib": 2048},
    {"utc_ms": 19900, "available_mib": 512}
  ],
  "swap_used_mib": 16,
  "swap_in_pages": 0,
  "swap_out_pages": 0,
  "full_stall_us": 0,
  "oom_kills": 0,
  "energy_j": 160,
  "energy_scope": "system",
  "estimated_peak_mib": 15000
}
```

- Use `host: server` for Spark or Strix driven from the Mac or Lima. Local
  evaluator telemetry stays under `evaluator`, even for loopback tunnels.
  Only use `host: evaluator` when the evaluator ran directly on the serving
  machine. This permits fallback to its [telemetry](telemetry.md) and sampled
  user-service memory. A Lima guest cannot make this assertion. Conflicting
  pressure counters retain the larger observation and flag the disagreement.
  If the local monitor recorded lower headroom than the imported sample
  series, the report uses that lower observation and flags the difference.
- All memory values use MiB. `ram_mib` is OS-visible MemTotal and must agree
  with the attached server inventory, which can supply it. Host usage for each
  phase is total minus available. Report model file size and engine-reported KV
  allocation separately. Neither can be added to host usage without risking
  double counting, especially on unified memory. Dedicated GPU memory needs
  separate measurement. `load_s` is elapsed cold start to ready, `warmup_s` is
  elapsed warmup after readiness. Keep both out of the measured wall time.
- Provide at least two strictly increasing, in-window Unix millisecond samples
  with `clock_error_ms`. Gaps including the window edges plus twice that error
  must stay within 15 seconds. The first and last samples must reach the outer
  quarters of the run after clock uncertainty. Partial coverage is flagged.
  Every sampler can miss transient peaks.
- If a guard or service incident was observed, include `event` with
  `guard_stop`, `oom`, `crash` or `restart`. Keep the full sequence in a service
  sidecar. Memory pressure and other clients can affect the entire host.
- Supply `energy_j` and `energy_scope` together only for a meter or cumulative
  counter delta covering exactly `created` through `ended`. Scope is `system`
  or `accelerator`. Omit energy when unavailable. Peak watts cannot establish
  energy use. Compare like scopes and windows. Operator values are assertions
  whose physical accuracy spark-eval cannot independently establish.

## Reading the result

The example has 15,872 MiB of sampled peak usage and 512 MiB of minimum
headroom, compared with 6,144 MiB free at peak load. Swap occupancy alone
does not establish active swapping. JSON null and a dash mean unknown.

| Status | Interpretation |
|---|---|
| `incident` | Check guard, restart and OOM evidence before interpreting task failures. |
| `pressure` | The run saw swap activity, full memory stalls or zero headroom. Inspect the counters and repeat before scaling up. |
| `incomplete` | Sampling, counters, run completeness or other evidence is insufficient for a clean comparison. |
| `estimated_only` | A supplied projection is available without measured workload memory. Negative estimated headroom means the projection exceeds RAM. |
| `unknown` | No serving-host or service workload peak is available. |
| `observed` | Host samples and pressure counters cover the observed workload with no detected issues. Check margin against expected background workloads before deployment. |

`peak_mib` covers the whole serving host. `service_peak_mib` is independently
sampled process or cgroup use. A lifetime high-water mark cannot establish the
peak during a particular run. Check `load_headroom_mib` as well as workload
headroom when planning restarts.

`verified_context` is the largest reported input count on a successful,
on-target context-curve attempt. `verified_concurrency` is the client overlap
achieved on a passing fixed queue with usage evidence. Incidents and conflicting
sidecar identities suppress both verified observations. A failed larger trial
stays in its original result. These are observations on separate workloads.
They cannot prove simultaneous GPU execution, the largest possible context,
or a sustainable service level. Repeat across launches and at the intended
joint load. Reported engine and declared context limits remain separate.
