# spark-eval

Which setup finishes real Pi coding work fastest on one DGX Spark, and what gets worse when we change it?

**Design draft · 23 December 2026.** This repository currently contains documentation only. No runner, benchmark results or approved baselines exist yet. The [second review](docs/design.md#round-6-decisions) records decisions through Q46. Implementation is on hold until explicitly requested.

| I want to… | Read |
|---|---|
| Walk through a comparison and see the first milestone | [Implementation plan](docs/implementation.md) |
| Decide what belongs in the first version | [Design and decision tree](docs/design.md) |
| See what a short run or a Pi task would measure | [Workloads and scoring](docs/workloads.md) |
| Understand what can be compared after an upgrade | [History and regressions](docs/history.md) |
| Reproduce or interpret an author's benchmark | [NInfer, Hibana and external benchmarks](docs/upstream.md) |

## Target use

- Pick a daily driver for one interactive Pi session. Check two and four simultaneous sessions separately. Rank interactive use by absolute foreground latency under load and unattended work by successful tasks per hour. Eight is optional.
- Recheck engine revisions, weight snapshots and setting changes against a known baseline.
- Measure generated tokens per second, time to useful output and time to a correct result. Keep coding quality and reliability visible beside speed.
- Exercise code review, bug finding, repair and longer changes. Keep routine checks small enough to run during tuning.

A first comparison should answer a concrete question such as **does switching from exact to W3 finish the same repairs sooner without losing a correct fix or introducing a false review finding?** Published numbers motivate that experiment. Local paired runs would decide it.

See [Round 1](docs/design.md#round-1-decisions), [Round 2](docs/design.md#round-2-decisions), [Round 3](docs/design.md#round-3-decisions) and [Round 4](docs/design.md#round-4-decisions).
