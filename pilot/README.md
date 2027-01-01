# maxbrrr 0.2 · operator guide

Run from the root of a frozen 0.2 checkout. The Go controller handles requests, scheduling, grades, evidence and reporting. The shell wrapper manages the private output directory and SSH lifetime. For provisioning and specialist commands see [worker setup and research operations](RESEARCH.md). The [working agreement](../docs/v2-plan.md) records the protocol and decision gates.

## Qualify

Prepare the dedicated eight-vCPU Lima guest once with `bash pilot/setup.sh`. Keep it idle and run **one controller at a time**. Use `./brrr qualify` for offline Go race tests, vet, reference and defect checks, independent fixtures, valid alternative implementations, boundary controls, synchronized loads, streamed loads and the complete two-endpoint simulation. Each step retains private records, including failed gates. No model or credential is needed. A stale lane marker or ambiguous guest failure needs inspection before further use.

`./brrr run simulate` isolates the actual scheduler and two local SSE fixtures. It uses the real HTTP client, lane groups, refill, grading and audit path. It can qualify the runner under a fixed workload. Only a separate live check can assess the current deployments.

## Run

Coordinate access before use. Point **two operator-managed loopback tunnels** at already running endpoints. Put a copy of [the example](pair.example.json) under `.local/v2/pair.json`. Treat every field as an example, including context and effort mapping. Fill in the served model IDs, engine commits, weights, full recipe digests and distinct launch IDs. Record context **per request**, verify the reasoning parameter on each engine, and attest numeric DRY zero on Infernix. `template` sends chat template kwargs with thinking enabled. `reasoning_effort` sends the top-level field. Use one common effort. No credentials, proxy, redirects or engine management. The controller checks the advertised models, context when available, conservative request size and stream identity. This does not prove a backend applied the seed, precision, template or launch settings.

| Command after `./brrr run` | Work per deployment |
|---|---|
| `screen .local/v2/pair.json` | 12 C1 requests across delta, merge, ledger and parser. Three seeds, 90 seconds per call, 12,288 output tokens, 30-minute outer budget. |
| `check .local/v2/pair.json` | Two solo and four simultaneous C4 blocks per endpoint, each with the same six tasks and requested seed. Both endpoints take each lane group. |
| `standard .local/v2/pair.json` | Six tasks × three seeds × C1/C2/C4, then six repeated C1 controls and one fixed review per eligible miss. |
| `standard5 .local/v2/pair.json` | Five seeds, 90 first attempts, six repeats and the same revision policy. |
| `capability .local/v2/pair.json` | Parser, window algorithm and envelope at C1, three seeds. 900 seconds per request to investigate operational timeouts. |
| `extended .local/v2/pair.json` | Deployment planner and constrained quota repair at C1, three seeds, 900 seconds per request. |

Except for the screen, these are **separate** six-hour maximum runs with a 24,576-token request cap. The default operational allowance is 270 seconds. Admission reserves another 55 seconds for grading. Already admitted jobs drain. A six-hour cutoff can leave partial results. The screen and hardware check are separate from the standard clock. Run the hardware check once per unchanged launch and checkout. Keep calibration, setup and all-in operator time visible.

A standard block sends the same requested task and seed to each side. Each finishes its own queue and both drain before the next block. Four independent graders per side share no work across sides. The assignment rotates with the seed. Slots refill on response, with a bounded queue of four pending grades. Only resolved primary misses with source receive the original task, source and one [fixed prompt](recovery.go). Keep revision results separate from direct accuracy. Sparse revision queues measure the policy at actual occupancy.

The separate paid profiles `hosted-screen-low`, `hosted-standard-low` and `hosted-standard5-low` also accept the suffix `-high` in place of `-low`. Each pins Qwen4 on Featherless BF16 through OpenRouter and denies data collection. Set `OPENROUTER_API_KEY` in the host environment. Set an account spending limit. Hosted campaigns include their own probe screen and use the hosted scheduler. They have no paired hardware control. Never pool the two protocols.

`./brrr run hosted-coreweave-low` runs the three-seed Qwen4 standard low campaign on CoreWeave BF16. It changes only the provider pin in requests. Use this as a separate comparison when investigating shared capacity. Keep the original route’s failures and costs. Never substitute individual cells.

`./brrr run hosted-nano-default` is a separate paid three-seed standard campaign. It explicitly allows provider data collection for Mistral’s contributor route. Use only with shareable benchmark inputs. Revisions include the previous answer. This command checks the catalog default of high and omits the reasoning parameter on every request. It allows no fallback. Precision is unknown. Use `inspect-nano` in the [catalog check](RESEARCH.md#run-one-paid-workflow) before spending.

Use `./brrr run hosted-nano-zdr` for the same Nano schedule on `mistral/zdr` with collection denied. This is a separate paid command for accounts that disallow contributor routing. Check with `inspect-nano-zdr`. A 400, 404 or 422 during probes stops the campaign before the coding screen. Resolve routing before starting a new campaign. Never treat a routing denial as a model score.

## Report

Run `./brrr report RUN_ID` offline using the ID printed to stderr. A hosted campaign also prints child IDs. Prefer the campaign ID. Both complete and interrupted runs retain the original evidence. Missing requests, unknown usage and pending audits earn no credit. A static queue with unresolved parent coverage can have planned count -1. Inspect stage completeness before using any counts. Never resume into an old directory.

Use `./brrr report STANDARD_ID CHECK_ID` to explicitly link a live control. Require matching build, worker, effort, task and audit identities, ordered deployments and launch IDs. Retain the output even on a failed gate. Require a green offline qualification, a valid live check, and measured joint occupancy before comparing hardware. The live check requires reported prompt counts to match, completion volumes with at most 5% between the smallest and largest observations per task, consistent cached-token counts when reported, matching verdicts, a maximum 15% median slowdown per endpoint, 10% group skew, 2 s p95 grading and 100 ms launch spread. Cache state and unrelated host load remain potential confounders. A mismatch is inconclusive.

Read the raw number of passes on **both** fixture sets and the subset delivered bare without removing an outer Markdown fence. Rates use each side’s own drain, including its grades and holdouts. Overall elapsed includes the shared barriers and repeat. Output tokens per second include prefill and HTTP service and require complete counters. A successful response without trustworthy counters can still be graded. Failed timing gates suppress comparative rates. A nonzero run exit can therefore have useful correctness evidence.

Keep `.local/v2` private, including projections until reviewed. Only publish allowlisted aggregate fields. Preserve separate model, engine, effort and recipe labels in the results repository. Keep every failure, select baselines explicitly and compare repetitions before attributing a difference to an engine.

## Retry rate-limited coding requests

After a completed hosted campaign, `./brrr run retry-429 CAMPAIGN_ID` starts a **separate paid supplement**. Run once with the same environment key and worker. It selects only HTTP 429 coding requests with neither a source nor usage. The original model, route, task, prompt, seed and allowance must match. A repeated rejection waits 5, 10, 20 and 40 seconds before subsequent waves, with five reissues at most and a 90-minute overall limit. A new eligible direct miss gets its one ordinary revision. A rejected revision is retried with the identical prior answer. Screen tasks get no revision. Probes, timeouts, grading errors and wrong answers are never retried by this command.

Use `./brrr report RETRY_ID` after completion. The answers section counts resolved standard tasks and genuine revision outcomes. Keep unresolved cases visible. Original 429s and any further rejected waves remain in private history and do not count as coding mistakes. Use the original campaign to assess service availability. Retry blocks contain fewer concurrent requests, so their times cannot repair a C1/C2/C4 comparison. A second launch against the same campaign is refused to prevent duplicate billing.

For a campaign that also lost a stream before any visible answer, choose `./brrr run retry-missing CAMPAIGN_ID` **instead of** `retry-429`. This includes the same 429s and permits one reissue of an incomplete HTTP 200 coding stream with no visible delta, usage or provider error. The original generation may have been billed. An incomplete replacement remains unresolved. A timeout or length stop stays final. Both modes share a single claim.
