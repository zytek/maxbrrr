# Hosted comparisons via OpenRouter

Use a hosted reference to compare coding outcomes, tool reliability, billed usage and end-to-end service latency. A high-precision route can help identify cases worth reproducing locally. Isolate a quantization effect with a matched local comparison using the same build, template, tokenizer, cache policy, reasoning and sampling settings.

## Select and inspect a route

The [example profile](../profiles/openrouter-qwen4-bf16.toml) selects Qwen4 35B A3B through Featherless. Use a separate named profile for each provider or precision. Keep the official HTTPS base URL and exact public model ID. Copy the canonical slug from [models](https://openrouter.ai/api/v1/models) and the tag, provider name and quantization from the [model endpoints](https://openrouter.ai/api/v1/models/qwen/qwen4-35b-a3b/endpoints). Verify the card and revision independently. Do not silently substitute Qwen3.8 Flash for Flash Next.

From the evaluator checkout with the [data root prepared](operations.md#using-a-separate-data-checkout), inspect without a key or generation.

```sh
uv run --frozen brrr --root ../maxbrrr-results inspect -p openrouter-qwen4-bf16
```

The client rechecks both public lists before a run. A missing model, changed canonical slug or missing matching route stops dispatch. Listing does not guarantee capacity. [Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection) uses a single allowed tag, one precision filter, required parameters, denied data collection and disabled fallbacks. A base tag can cover several regions or variants. Select the most specific published tag. A BF16 label is a provider claim about the route. It does not establish exact weights, computation precision, KV precision, runtime software or first-party service.

The client translates local template controls into [reasoning effort](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens). Off becomes `none`, standalone template default omits the field, other levels pass through. Unsupported advertised levels stop a run or are skipped in a sweep. A supported effort can still alter the prompt or token budget differently across engines. Record differences in the archive. Review sampling fields for unsupported parameters. A rejected request stays failed.

## Run only after setting a budget

Set a dedicated key limit and budget on OpenRouter first. Supply `OPENROUTER_API_KEY` through the trusted runner's environment. Keep it out of files and command arguments. Local endpoints continue to use `MAXBRRR_API_KEY`. No local dollar cap is enforced. Warm-ups, retries, tool turns, failed generations, sweeps and replays may all incur charges. Check the account after a small pilot. Even `--smoke` can spend credits.

The following commands **send data and may incur charges**. Use only inputs approved for third-party processing. The first example runs up to six synthetic tool requests with a 2,048-token cap each. The replay example uses a previously measured public workload and needs its private replay bundle. Review the dry run first.

```sh
uv run --frozen brrr --root ../maxbrrr-results run agent-probe --original -p openrouter-qwen4-bf16 --smoke
uv run --frozen brrr --root ../maxbrrr-results replay LOCAL_RUN -p openrouter-qwen4-bf16 --dry-run
uv run --frozen brrr --root ../maxbrrr-results replay LOCAL_RUN -p openrouter-qwen4-bf16
uv run --frozen brrr --root ../maxbrrr-results compare LOCAL_RUN HOSTED_RUN
```

For hosted quality suites select `--original` and replay only compatible historical inputs. The local quality-v1 thinking allowance cannot be guaranteed by this route. Keep hosted scores in a separate series. Run directly on the client. Speed, agent-probe and tool-decisions work on macOS. Use a [qualified Linux client](operations.md#environment-and-isolation) with HTTPS access for standalone grading, Pi and application workloads. Prepare matching fixtures and the same frozen inputs there. Run Pi only on shareable workspaces since tool results and code can be sent upstream. The trusted bridge supplies the route and key outside the sandbox. The LAN-only Lima dispatcher does not forward credentials or accept OpenRouter targets. Private captures, packs, timed stability loops, diagnostic rechecks, raw recording, launch evidence, server inventory and telemetry are unavailable for this profile. Replay omits inherited local telemetry. Fresh context curves estimate prefix lengths. Prefer replay of calibrated inputs.

## Reading the result

The run stays on the same workload and rubric versions for matching. `settings.routing=openrouter-v1` identifies this request adapter. Check requested `remote_model`, `provider_tag`, `quantization` and `wire_effort` against `evidence.catalog_*`. Runtime precision remains unknown. A response naming another model or provider fails the attempt. Missing identity fields leave the corresponding match count below the number of requests. Check every stream in multi-turn work.

[Usage accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting) supplies credits. Compare `openrouter_cost_reports`, `openrouter_model_matches` and `openrouter_provider_matches` to `openrouter_requests`. A partial cost leaves `openrouter_cost_credits` null. Include the warm-up separately when reconciling with billing.

The client retains observable wall times and token counts. Gateway buffering and routing prevent controlled decode attribution. Hosted runs stay exploratory, with controlled timing deltas withheld by `compare` and no local baseline promotion.

Some OpenRouter streams repeat the terminal finish reason in their usage chunk. The parser accepts one matching, payload-free trailer with usage for hosted requests. It includes the cost and token counts while retaining the timestamp of the last generated payload. Late content and contradictory finish reasons remain errors. The same validation applies to Pi tool turns.

On hosted tool turns Pi can echo prior assistant reasoning as a list of text blocks. The trusted bridge accepts only the reasoning.text form with text, format and a nonnegative integer index. It rejects mixed reasoning fields, extra keys and non-text blocks. Local requests retain the existing validation. Treat earlier runs that stopped with pi_request during this exchange as integration failures and retain them separately from their replays.
