# Qwen4 35B A3B on Spark and Strix

**Historical plan.** For the new local baseline use [staged benchmarks](staged-benchmarks.md) and `uv run brrr plan --stage baseline`. Keep the pinned builds and memory settings below, require DRY zero on Spark, and use quality-v1 budgets and application-v2 grading. The previous DRY setting, ceilings and schedule below describe only the archived campaign.

Prepared 2026-12-28. Find a reliable coding setup on each machine, first for one Pi session and then under load. Compare complete deployments. The quants, hardware, kernels, speculation, prompt handling and memory policies all differ.

## Freeze the deployments

| Dimension | Spark | Strix |
| --- | --- | --- |
| Host | ASUS GX10, NVIDIA GB10 | MINISFORUM MS-S1 MAX, AMD Ryzen AI Max+ 395 with Radeon 8060S |
| Profile stem | `infernix-qwen4-` | `halogen-qwen4-` |
| Build | [Infernix cdb0b6a2](../research/qwen4-infernix-cdb0b6a2.toml) | [Halogen 0.24.2](../research/qwen4-halogen-0242.toml) |
| Target | FastQ-RHT16 NVFP4, revision a3907a25 | HT4, revision 7f2bb081 |
| Prediction | DFlash2 IncoAI e21b88a6, n-gram and LM head | v2 MTP, sampled lookup enabled in the launch |
| Serving window | 262,144 per request | 262,144 per request |
| Shared KV pool | 1,048,576 INT8, four slots | 1,048,576 BF16, eight slots |
| Cache | 4,096 MiB host context, RAM-resident lookup volume | Mode 2 in memory, reuse can change outputs |
| Other effects | A4 experts, A8 prefill, screened head, DRY 0.8, stop guard, tolerant tools | Answer guard and template-aware effort mapping |

Start from the [mixed serving preset](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/cdb0b6a2be4c2d8b653a0e0d56c3074d4749a91c/recipes/qwen4-35b-a3b-262k-4lane-524k-pool.toml) on Spark and [documented HT4 agent settings](https://github.com/peonist-ai/halogen-flash-server/blob/v0.24.2/docs/qwen4-35b-a3b.md) on Strix. Record both capacity overrides in the launch evidence.

- Spark's local launcher passes `--kv-capacity 1048576` over the preset's 524,288. Keep four lanes and a 4,096-token prefill chunk. The GB10 startup planner estimates 10.9 GiB for KV, up from 5.47 GiB. Its 1,048,832 physical positions include [one extra 64-token copy-on-write page per lane](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/cdb0b6a2be4c2d8b653a0e0d56c3074d4749a91c/src/models/qwen4_exp/program/program_impl.h#L743-L747). Verify the override on the LAN launch too.
- Strix sets `HALOGEN_KV_POOL_POSITIONS=1048576` over the [default of twice the served context](https://github.com/peonist-ai/halogen-flash-server/blob/v0.24.2/deploy/entrypoint.sh#L194-L207). Keep eight slots and a 32,768-token prefill chunk. Check the effective pool in health after each launch because Halogen can reduce it under memory pressure.

Four 262,144-token windows now fit the configured token budget on each host. Compare the same number of active sessions. A larger pool can reduce evictions under load but reserves memory even for short sessions. Do not infer a speedup from capacity alone.

Keep vision out of the tasks. Use Spark's verified local model files. The earlier LAN launcher reads a different mount. A mount change needs its own manifest. Keep the existing memory and service guards. The latest two Qwen4 fixes affect multi-row draft width and cost decisions. Test C4 separately to cover them.

Halogen uses the evaluator's generic Chat Completions client. Identify it by profile, build and target when reading results. The installed HT4 and embedded FastQ template bytes match the [compatibility template](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/tokenizer-compat/chat_template.jinja) with SHA-256 starting `33d8fe1c`. Halogen reports the LF-normalized digest starting `fa5c7fb0`. Preserve both identities. Avoid the separate Infernix template override from the older review. Matching files alone cannot prove identical formatted prompts or tokenizer behavior.

## Sampling and budgets

Use **low and xhigh** for the main question. Include **high** as the [model card default](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/README.md) control. Medium maps to high here. These settings change the instruction in the system prompt. Check actual reasoning, retries, first useful action and time through verification. Less reasoning per turn can still mean more turns.

Request temperature 1, top_p 0.95, top_k 20, min_p 0 and presence penalty 0. Verify the default repetition penalty against the card's 1.0 and record Infernix DRY separately. Use the same stock Pi harness and timeout on both sides. Request the same seed across arms without assuming deterministic outputs.

| Workload | Total reply cap | Infernix thinking threshold | Halogen thinking threshold |
| --- | ---: | ---: | ---: |
| Synthetic probes and decisions | 2,048 | 1,536 | 1,024 |
| Standalone repairs | 8,192 | 6,144 | 6,964 |
| Standard Pi turn | 16,384 | 12,288 | 13,927 |

These are predictions for an unconstrained window with no additional thinking cap. [Infernix](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/cdb0b6a2be4c2d8b653a0e0d56c3074d4749a91c/src/serve/translate.cpp) reserves a quarter. [Halogen](https://github.com/peonist-ai/halogen-flash-server/blob/v0.24.2/docs/token-budgets.md) reserves the larger of 1,024 and floor(15% of the cap), confirmed in the installed API's answer_room function. Compaction, context pressure and closure tokens affect usable room. Record actual early closures and length stops. Never copy this table into observed evidence without launch verification.

## Readiness gates

1. Coordinate both GPU owners, confirm no unrelated traffic, and recheck available memory, thermal state, service lifetime and logs. Preserve Strix's warm state and label it. Measure cache reuse per attempt. Avoid describing a fresh prompt as a cold server.
2. On Spark verify the built binary, guard, local files and preset. The operator must launch the reviewed service on the trusted LAN interface. The convenience wrapper binds loopback and cannot serve this route as written. Obtain a firewall allowance scoped to the Mac and the chosen TCP port for the test window. Keep addresses, firewall details, machine snapshots and launch files private.
3. From the Mac, use the [separate results root](operations.md#using-a-separate-data-checkout) with the matching profiles, research and fixtures. Follow [paired setup](paired.md) with target aliases spark and strix. Requalify widths 1, 2 and 4 after a source or guest change. Check each endpoint from Lima using inspect. Require the exact alias and context.
4. Before each scored pair capture [fresh launch evidence](benchmark-workflow.md#bind-the-launch) for the actual process, model, template, recipe and requested mode on each host. Supply both server inventories. Keep a stable launch ID per process. Preserve raw operator logs privately and [sidecars](sidecar.md) where available. Unknown settings stay unknown. Keep validation separate from scored runs.

## Sequence

| Stage | Work | Pairing and interpretation |
| --- | --- | --- |
| Validation | One paired agent-probe at low, then xhigh, with `--smoke` | Verify usage, model, thinking, tools, stream termination and session isolation. Stop on transport or configuration errors, leakage or missing evidence. Keep model failures. |
| First screen | agent-probe, tool-decisions, single-repair-quick, screen | Low, xhigh and high on each host. Each suite has 6, 8, 4 and 4 planned attempts respectively. In total 132 scored attempts across both machines, excluding warm-ups and automatic preflights. Use 90 s per synthetic request and 600 s per standalone request or Pi process. |
| Coding depth | full, expansion, sessions, journey, repository-hard | Run low and xhigh. Add high if it preserves coverage and is competitive on screen. Check implementation and regression-test quality separately. Record every timeout and unresolved case. |
| Concurrency | mixed-agent at C2 then C4, foreground load separately | Start a solo C2 run then pair from its frozen inputs at combined width 4. Run C4 on one machine at a time. Fresh paired jobs default to C1. Report overlap, foreground latency and successes per hour. |
| Confirmation | Repeat the relevant suite and run confirmation and sessions | Use five independent bundles across at least two launches per candidate. Verify promising paired timing changes solo on the same fixtures before a decision. No automatic baseline. |

Within each suite, start with a fresh pair at seed 101. Replay one collected run ID on **both** destinations for the other efforts with `--inputs`. Check the input digest on all six results. For routine repeats use seeds 101–105, rotate the first effort and alternate low/xhigh order. Reusing the seed alone cannot recreate the random markers. If a seed is unsupported retain the failed attempt and start a separate unseeded series. Paired and solo runs have different scheduling conditions.

From the evaluator checkout this command only checks the local validation plan.

```sh
uv run --frozen brrr --root ../maxbrrr-results paired --suite agent-probe --seed 101 \
  --left-target spark --left-profile infernix-qwen4-low \
  --right-target strix --right-profile halogen-qwen4-low \
  --smoke --dry-run
```

For scored work follow the [paired commands](paired.md#score-and-repeat). Omit both validation flags, supply both evidence wrappers and inventories, and replace the suite and seed with `--inputs RUN_ID` for subsequent levels. A replay inherits validation status. Keep checkpoint, job and run IDs after an interruption.

## Decision record

Report first-pass and all-attempt coverage, new losses and gains, tool correctness, missed and false findings, unresolved work, median and range of validated time, total time per success including failures, reasoning tokens, cache counts and closure rates where available. Keep unknown metrics missing. Prioritize reliable correctness, then interactive latency at C1 and completed correct tasks per hour under load. Require matched evidence and confirmation before recommending a recipe. Treat creator figures as context unless the exact protocol matches.

Write reviewed measurements and research-linked recipes in the results archive. Cite normalized run digests in draft insights. OpenRouter is a separate optional, metered comparison after budget verification. Keep Flash Next and hosted calls outside this initial run.
