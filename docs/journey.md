# Persistent queue CLI

```bash
uv run spark-eval run journey -p reference --seed 101
uv run spark-eval replay RUN_A -p candidate
uv run spark-eval repeat report RUN_A --against RUN_B
```

Each run represents one job with four successive requests in the same Pi history and workspace. Start with validated job submission, add transactional batches with retry keys, add historical queries and streaming, then investigate a misleading ordering claim and provide a structured handoff. The final request checks a release instruction from the first turn and a concrete reproduction. The grade checks the reported result and actual program behavior. It cannot prove the model personally ran the reproduction.

Each stage gets its own Pi timeout. The full wall time includes all four stages, private grading and persistence. The verifier runs cumulative checks on a copy after each turn. The next prompt contains no grade or repair hint. Incorrect solutions can recover on later turns. Losing the source snapshot, conversation history or a valid interaction blocks dependent stages. A timeout may leave passing code on disk and still fails the interaction. The streaming check requires an answer before the next request arrives and allows two seconds per response in its isolated test process.

Inspect per-stage `checks`, `outcomes.snapshot`, `outcomes.stage` and `progress_*` entries. The repeat report counts all-stage success, final code passing and final handoff success separately. Seconds per success use the entire job. A repaired final stage cannot erase a regression. The suite measures observable continuity across Pi processes and makes no forced compaction claim. Raw snapshots, history, answers, traces and grading logs remain private under the executing runner's `.local/tasks/RUN_ID/`.
