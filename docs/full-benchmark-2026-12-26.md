# Paired full benchmark after Go grader v2

The fresh series uses the [new Go grader](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-26-go-grader-v2.md).
Use the Mac controller and the qualified Lima worker. Use SSH only to
manage one guarded GB10 service at a time, with weights on NFS. Verify
the active process, artifact metadata, template, recipe and evidence
snapshot before and after each job. Send inference directly over LAN.

## Matrix fixed before generation

| Arm | Profile | Active drafter | Reasoning |
|---|---|---|---|
| QL | `infernix-qwen4-low` | DFlash2 | low |
| QX | `infernix-qwen4-xhigh` | DFlash2 | xhigh |
| M | `flash-low` | MTP | low |
| D | `flash-low-dflash2` | DFlash2 | low |

For each seed request 101, 202, 303, 404 and 505, generate an independent
private bundle for each suite. Replay the bundle from its first run on
the other three arms. Use `--timeout 300` and stock Pi, with one trial
per run. Freeze the same review, engine revision, settings and workload
within each arm. The temperature stays at 1.0. No promise of deterministic
output follows from the requested seed.

| Suite | Runs | Planned attempts | Readout |
|---|---:|---:|---|
| `full` | 20 | 320 | 16 sequential tasks, wall seconds per strict pass, losses by requirement |
| `parallel-agent --concurrency 4` | 20 | 240 | 12 tasks per queue, cost once per queue, observed overlap |
| `tool-decisions` | 20 | 160 | Eight isolated decisions, exact arguments and bytes |
| `task` harness study | 24 | 72 | Three draws each on two defects and two clean reviews |

Alternate QL/QX and M/D order on successive seeds. Restart Qwen4 after
each pair of seeds. Use a fresh launch for each Flash arm and seed.
Keep the two model families in separate blocks. Note residual time-of-day
and cache effects. Do not silently drop failed launches or retry individual
misses into the main series.

For the harness study use QL and M, seed 606 and three trials with
`bash-dispatch-review`, `go-leases-clean`, `python-batches-review`
and `typescript-quota-clean`. Rotate stock, example and schema order
by case and model. Keep a distinct input bundle per case. Require observed
treatment exposure. Inspect the complete answer when issue detection and
protocol compliance disagree. Track false positives on clean fixtures.

## Decisions

* Compare costs separately by workload. Retain all failed attempts in elapsed
  time. Flag missing counter evidence, service incidents and unresolved jobs.
  Show optimistic and pessimistic bounds if judgments remain open.
* On Flash, use the same binary and capacities. Look for at least 10% lower
  cost per strict pass without new critical misses. Check paired time on shared
  passes, the effect of excluding each task, exact writes and service health.
  No capacity or numerical equivalence claim follows from these runs.
* Estimate a Qwen4 retry policy separately. Trigger only from a publicly
  checkable invalid review shape or an agent-visible failed verification
  with no subsequent successful verification. Never use hidden correctness to
  trigger escalation. Charge both attempts and enforce the same overall time.
  Paired offline estimates do not establish the performance of a live router.
* Treat repeat draws as clustered by task. Keep confirmation and long-session
  tasks in reserve. A baseline change requires a separate explicit decision.
* After collection, request independent reviews of grading, operational
  evidence and intervention quality. Rank recommendations by demonstrated
  impact, validity, regression risk and implementation cost. Retest any
  new scoring behavior on archived evidence before adoption.
