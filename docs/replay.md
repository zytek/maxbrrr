# Replay and paired runs

Every new measured run writes a private recipe under `.local/replay/RUN_ID.json` before warmup. Keep it together with `results/RUN_ID.json` and the matching fixture revision. Losing the recipe prevents replay. A digest in the public record cannot reveal the challenge values. Keep recipes, generated files, raw requests, private fixtures and traces out of Git.

```bash
uv run spark-eval run full -p reference --seed 101 --change A1
uv run spark-eval replay RUN_A --dry-run -p candidate
uv run spark-eval replay RUN_A -p candidate --change B1
uv run spark-eval repeat report RUN_A --against RUN_B --expected 1
```

Substitute actual run IDs. Add `--runner lima --target ALIAS` for the guest. The replay destination always comes from a selected profile. Supply current launch evidence as for a fresh run. The dry run checks local recipe integrity, rebuilds the plan and lists declared profile changes. It never contacts an endpoint or checks deployment readiness.

The second row of each [AB or BA pair](repeats.md) should reuse the first row's ID. Start a fresh run on the next pair. The report checks recipe digests by position and flags reuse across repeats. Replay preserves the original seed request, including omission. For a different seed policy, use the full run command with `--inputs RUN_A` and the desired `--seed` or `--unseeded`. Changing fixtures, limits, ordered jobs or a checked protocol setting requires a new series. Use `--parent RUN_A` alone for fresh challenges with lineage, including legacy records with no recipe. Diagnostic subsets and standalone sweep points require a fresh ordinary run to establish their own profile and plan. Existing SSE recording files still work with `replay PATH.json` for offline parser checks.

## Reading the evidence

- The private recipe derives markers, revisions, release values and shared prefixes by stable key. Concurrent worker ordering cannot change them. Time-limited stability runs share the same sequence but may finish different numbers of jobs.
- Context-curve calibration occurs before the timed suite. Replay reuses the saved filler line count and revision across tokenizers. Inspect actual prompt usage on both endpoints. Keep earlier timings with in-suite calibration separate.
- Matching `evidence.input_digest` means the same recipe and workload contract. For Pi, compare `outcomes.initial_request_hash` for the first serialized request of each invocation. The existing `request_hash` covers the adaptive sequence. Different later messages are expected when actions diverge.
- Changes to sampler, reasoning, actual context, model, tools, generated system metadata, compaction, cache state or runtime can affect requests and results. The recipe controls benchmark inputs. It cannot guarantee identical Pi metadata or server behavior. Check those separately. A configured seed alone provides no input pairing.
- There is no automatic baseline backup. Preserve selected recipes in restricted storage and test restoring them with `replay RUN_ID --dry-run`.
