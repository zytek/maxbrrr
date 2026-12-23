# Optional Codex review

Use this when deterministic checks leave a question about scope, maintainability, false positives or a missed defect. The command reviews one completed Pi attempt at a time. It does not change the score, settle a pending finding, promote a baseline or add judge time to the benchmark.

## Prepare a local preview

Choose a saved run and an exact attempt key, including its trial number. Replace `MODEL_ID` with the Codex model to request.

```sh
uv run spark-eval judge RUN_ID python-pagination-fix.1 --model MODEL_ID
```

This step works offline. Inspect the printed file under `.local/judges/RUN_ID/CASE.TRIAL/`. It contains the versioned rubric, requested judge model, task prompt, deterministic status and check results. A repair includes the submitted diff. Reviews and investigations include the original visible source and the submitted answer. The evaluator excludes engine and candidate model metadata, run IDs, raw traces, hidden tests and reference fixes. Task contents, file names and answers can themselves reveal identities or secrets. Skip the review if the packet is sensitive or compromises blinding.

The command checks the fixture revision and the saved submission hash. Old attempts without artifact hashes, missing files, ungraded errors and packets over 256 KiB are ineligible. A review awaiting adjudication is eligible for advice and remains pending.

## Authorize one external call

**This sends the reviewed content, potentially including private code, to Codex.** Only proceed if authorized. Repeat the command with the printed SHA-256 digest of the exact preview. Permission to run Pi or capture a private case does not authorize a judge call.

```sh
uv run spark-eval judge RUN_ID python-pagination-fix.1 --model MODEL_ID --approve-send SHA256
```

Use a trusted, authenticated Codex CLI. The evaluator checks the saved preview and regenerates it before invoking `codex exec`. It submits the JSON through stdin in a temporary directory, requests an ephemeral read-only session, ignores user configuration and disables shell tools, web search, hooks, computer use, subagents and memory reads. These flags reduce exposure. The CLI still uses its own authentication and system instructions. The read-only sandbox permits reads. A managed installation, wrapper or future CLI release could expose additional tools, MCP servers or connectors despite these settings. The evaluator cannot audit those controls or enforce a host-level network boundary around Codex. Use a dedicated authenticated environment with no unrelated projects, credentials, tools or connectors available for untrusted submissions. If that cannot be arranged, keep the preview offline. Local flags cannot guarantee provider retention or prove which remote weights served the request. The model recorded here is the one requested. The default timeout is 180 seconds. Override it with `--timeout SECONDS`. There is no automatic retry.

## Interpret the result

Each invocation creates a separate private `review-*.json` beside the preview. It records provenance, elapsed judge time and either a failure category or structured advice. A `concerns` result requires findings with severity, artifact name, exact supporting quote and explanation. The evaluator checks that quotes exist in the named artifact. A human must still verify the interpretation. A `clear` result means the judge identified no additional issues. An `uncertain` result means the evidence was insufficient.

Exit 0 indicates successful preview or completed advice, 1 indicates an unsuccessful review or output write and 2 indicates invalid inputs or missing approval. Keep both previews and findings private. Remove their folder manually when no longer needed. Removing an expired Pi workspace does not erase these copies.
