# Improving Pi reliability on Qwen4 and Flash Next

Research notes · 26 December 2026 · maxbrrr `26837af` · Pi 1.11.0 · GB10 Infernix `82500f47`

**Start with numbered reads and a review schema on the existing deployment.** For a model change, try Pi-Agent v5 for tool selection and Harness Hub for fewer tokens per solved job. The installed GB10 Infernix build cannot load either adapter directly. Check the existing vLLM installation before downloading another base model.

The December trials used the original models. All adapter and alternative quantization results below come from their publishers. None has been reproduced locally. Use the [original report](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-gb10.html), [Pi ledger](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-25-pi.csv) and [day results](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-day-results-2026-12-25.md) as the reference for what happened on the Spark.

## Choose a change by failure mode

| Observed problem | First experiment | What to measure |
|---|---|---|
| Correct diagnosis, wrong source line | Show 1-based line numbers in Pi's read results | Correct location, quoted evidence, strict pass and added input tokens |
| A finding returned without the required JSON envelope | Give both complete examples, then separately try a server-enforced schema | Malformed answers, missed defects and false positives |
| Changes outside the requested files | Reject out-of-scope edit and write calls with a recoverable error | Blocked calls, successful recovery and actual final file changes |
| Identifiers copied incorrectly | Keep the Qwen4 DRY multiplier at zero as a control | Exact writes, end-to-end recall, loops and timeouts |
| A working Go fix with an ineffective regression test | Require the test's own assertion to fire well before the suite deadline and replay it on both versions | Functional repair, assertion on buggy code, timeout and pass on repaired code separately |
| Unnecessarily long Flash Next runs | Compare low with a smaller thinking cap to unchanged low and medium | Strict wins and losses, first tool, total time, turns, loop interventions and cap hits |
| Wrong tool, argument or repeated failed action | Test Pi-Agent v5 against the same base with the adapter disabled | Tool selection, exact arguments, recovery and verified task outcome |
| Long delay before the first tool | Match cache state, prompt depth, concurrency and deadlines | First-tool latency including jobs that never reached a tool |

The [prompt guide](gb10-prompt-guide-2026-12-25.md) and [overnight findings](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-overnight-2026-12-25.md) cover the prompt, copying and cache experiments. Complete JSON examples moved the VeloEngine Flash Next queue from 54/72 to 69/72, largely on one repeated Python case. Disabling DRY on Infernix Qwen4 moved end-to-end identifier success from 5/50 to 47/50. Keep a loop check when relaxing repetition penalties.

### How much the grader explains

The original single-agent suite repeated 16 distinct fixtures five times. Qwen4 low passed 11/20 investigations while matching the predefined cause, trigger and expected result on 20/20. It got the actual result right on 17/20. A diagnostic replay changed only line numbers where the exact quoted line appeared once in the specified file, then ran the [original grader](../src/spark_eval/analysis_tasks.py) again.

| Cumulative diagnostic on 80 attempts | Qwen4 low | Flash Next medium | Flash Next low |
|---|---:|---:|---:|
| Original strict passes | 55 | 65 | 74 |
| After fixing uniquely identifiable line citations | 61 | 68 | 74 |
| Also credit functional Go fixes that missed only the required regression test | 66 | 72 | 75 |

Keep the original scores. The last two rows show sensitivity to selected requirements. They do not predict the gains from changing Pi. A citation validator can check a quote against the file the agent saw without accessing any hidden answer. A valid citation can still identify the wrong operation.

## Changes to try with the existing models

### Pi tools and structured answers

The [Pi bridge](../src/spark_eval/pi.py) starts Pi with extensions disabled, allows only `read`, `bash`, `edit` and `write`, and rebuilds requests on the trusted side. Installing a package in the user's normal Pi profile will not change those trials. Give each proposed harness variant its own version and keep the original as a control.

1. **Numbered reads.** Start by changing only the text returned to the model on read-only tasks. Preserve actual file offsets on paginated reads and separate line labels from quotable source text. [Pi 1.11 extension hooks](https://github.com/earendil-works/pi/blob/v1.11.0/packages/coding-agent/docs/extensions.md) include `tool_result` for this purpose. Existing examples to review include [pi-bulk-read](https://pi.dev/packages/pi-bulk-read), [pi-linehash-edit](https://pi.dev/packages/pi-linehash-edit) and [pi-hashline-edit-pro](https://pi.dev/packages/pi-hashline-edit-pro). The latter two also change editing behavior, so evaluate them separately.
2. **Structured reviews.** Compare complete examples alone against the same examples plus Chat Completions `response_format` with `json_schema`. [Infernix supports JSON constraints alongside tools](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/docs/serving.md#L217-L282). Supply the public response shape through the trusted bridge. Check that tools still work and the final object is complete. Keep schema failures distinct from wrong findings. Never include the expected defect, location or private probes in the schema.
3. **Edit scope.** A Pi `tool_call` hook can block disallowed edits and explain the writable paths. Bash can also change files. Preserve sandbox isolation, independent collection and the final scope check.
4. **One verified retry.** Flash low passed 12 of the 15 cases medium missed in separate runs. The 77/80 union assumes perfect knowledge of failures. Compare medium alone, low alone, medium then medium, and medium then low. Trigger one fresh retry only on visible errors such as invalid citations, malformed JSON, forbidden writes or failing public tests. Report undetected misses and total retry cost. Keep hidden grading independent.

### Flash Next reasoning budgets

In the [Flash Next template](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/tools/chat_templates/qwen3_8.jinja#L52-L78), low adds a brevity instruction, medium adds no special effort sentence and high maps to xhigh. [Qwen4-35B](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/tools/chat_templates/qwen4_35b-a3b.jinja) maps medium to high. Check the [Flash Next](https://huggingface.co/Qwen/Qwen3.8-Flash-Next) and [Qwen4](https://huggingface.co/Qwen/Qwen4-35B-A3B) cards when changing templates or samplers.

All 741 Flash low and medium requests had a 12,288 thinking budget within a 16,384 output limit. Low used more reasoning on 76/80 task-repeat pairs, with 199,167 vs 82,103 Pi reasoning tokens and 381 vs 262 tools. Eight of nine extra passes came from Go cancellation and Bash dispatch. On the other 14 fixtures the scores were 65/70 and 64/70.

The following counts come from the server journal for the 15 original single-agent Infernix runs. Each cell counts requests whose observed thinking exceeded the proposed per-response limit.

| Proposed limit | Flash low, 424 requests | Flash medium, 317 | Qwen4 low, 322 |
|---|---:|---:|---:|
| 1,536 | 36 | 5 | 8 |
| 2,048 | 25 | 0 | 4 |
| 3,072 | 7 | 0 | 0 |

Start with [`--default-thinking-budget 2048`](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/docs/serving.md#L448-L490) on Flash low. Keep the output cap fixed. The engine can insert a closing instruction at the boundary, affecting later actions. Count actual interventions and replay whole jobs before claiming a time saving. A per-response cap cannot bound the number of turns.

## Qwen4-35B-A3B adapters

### Pi-Agent v5 for tool selection

[James Arslan's Pi-Agent v5 LoRA and evaluation](https://huggingface.co/jamesarslan/Qwen4-35B-A3B-Pi-Agent-LoRA) · [Adapter targets](https://huggingface.co/jamesarslan/Qwen4-35B-A3B-Pi-Agent-LoRA/blob/main/adapter_config.json)

The rank-8 adapter targets attention, linear attention and shared expert projections. The standalone F16 GGUF is about 25.87 MiB. The author compared it with stock UD-IQ4_XS in llama.cpp on an RTX 5090.

| Author's benchmark | Stock | v5 |
|---|---:|---:|
| BFCL v3 function calling | 1,377/1,820 | 1,617/1,820 |
| Pi + MCP sampled | 186/240 | 209/240 |
| Pi + MCP thinking off | 183/240 | 206/240 |
| Held-out Pi coding patches, 20 tasks × 3 | 53/60 | 56/60 |
| SWE-bench Verified subset | 15/20 | 14/20 |

Tool selection is the strongest lead. The coding results are mixed, and the local suite disables MCP. Test exact tool arguments, recovery after an error and full repairs with the original four tools before introducing more tools.

The [Yanyun233 Basalt Standard NVFP4 pack](https://huggingface.co/Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Basalt) is a 31.90 GiB deployment candidate. It combines a Swift Qwen4 base, Pi-Agent v5 and AtomicChat with a different quantization, MTP and DFlash2. The publisher's benchmark results came from GGUF exports. Verify pack compatibility with the installed Basalt release and score this combination independently. It cannot isolate the v5 effect.

### Harness Hub for efficiency

[Multi-effort research](https://huggingface.co/blog/qwen4-harness-adapters) · [PEFT weights and evaluation](https://huggingface.co/harness-hub/Qwen4-35B-A3B-pi-adapted) · [GGUF files and instructions](https://huggingface.co/harness-hub/Qwen4-35B-A3B-pi-adapted-GGUF)

Use the multi-effort release, trained jointly at low, high and xhigh. The rank-32 adapter targets Q/K/V/O projections in ten full-attention layers. Harness Hub measured the merged BF16 model on vLLM with Pi 1.8.0, Chat Completions, HF tokenizer mode, temperature 1, 256K context, up to 64K output tokens per call and 100 steps. The Spark trials had a much smaller per-call allowance.

| Benchmark | Effort | Mean solve rate over three attempts, base → adapted | Output tokens per solved attempt, base → adapted |
|---|---|---:|---:|
| Terminal-Bench 2.1 | low | 66.9% → 62.4% | 13.7K → 12.5K |
| Terminal-Bench 2.1 | high | 67.2% → 68.6% | 14.3K → 12.9K |
| Terminal-Bench 2.1 | xhigh | 74.8% → 76.4% | 37.4K → 33.4K |
| SWE-bench Pro hard 51 | low | 66.0% → 65.0% | 25.2K → 16.9K |
| SWE-bench Pro hard 51 | high | 69.3% → 69.3% | 26.0K → 18.8K |
| SWE-bench Pro hard 51 | xhigh | 84.3% → 84.3% | 47.7K → 38.7K |

All reported accuracy-difference intervals include zero. Token comparisons use tasks solved by both models. Check all-job wall time separately. For llama.cpp, choose the 13.8 MB F16 adapter on a compatible base GGUF or the 60 GB merged Q8_0. Applying the adapter to the merged file would apply it twice. The reported BF16 evaluation does not establish GGUF performance.

### AtomicChat for a smaller intervention

[AtomicChat Pi LoRA](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Pi-LoRA) targets only the final layer's query and value projections. The rank-8 adapter improved UltraTerminal from 79/96 to 85/96, with a paired interval spanning zero. Both versions solved 4/4 Open Library issues. One issue dominated the change from 41m42s to 27m59s. This is a useful small adapter for testing the loader and a secondary reliability candidate.

## Flash Next and alternative quantizations

**[Swift 1.5 Flash Next](https://huggingface.co/ukisai/Swift1.5-Qwen3.8-Flash-Next)** targets overthinking. The headline 63.4% reduction is median thinking on GPQA at xhigh. On Terminal-Bench 2.1, the reported score went from 67.64% to 69.66% while mean generated output rose 11.9%. Those trials used Terminus-2 and BF16. Test actual Pi turn count, output, timeout rate and strict success. No comparably documented Pi-specific Flash Next adapter surfaced in this review. The [Qwen3.8-27B Pi adapter](https://huggingface.co/harness-hub/Qwen3.8-27B-pi-adapted) targets a different model.

- [Extracted Swift LoRA](https://huggingface.co/nchapman/Qwen3.8-Flash-Next-Swift-1.5-LoRA) is a roughly 310 MB approximation of the fine-tune. Verify its targets and compare to the unmodified base.
- [Swift NVFP4](https://huggingface.co/ukisai/Swift-1.5-Qwen3.8-Flash-Next-NVFP4), [GGUF](https://huggingface.co/ukisai/Swift-1.5-Qwen3.8-Flash-Next-GGUF) and [Basalt](https://huggingface.co/kyunle/Swift-1.5-Qwen3.8-Flash-Next-NVFP4-basalt) require separate capacity checks. The Basalt file alone is about 123 GiB. Verify resident memory, embedding offload, KV and startup headroom before attempting it on a 128 GB-class machine.

**[CURV Q4_K_G2](https://huggingface.co/curv-institute/Qwen4-35B-A3B-GGUF)** is a Qwen4 quantization candidate. The [release record](https://huggingface.co/curv-institute/Qwen4-35B-A3B-GGUF/blob/main/gates/RECORD-qwen4-v2.md) describes a 36.18 GB package, 27.67 vs 27.00 passes out of 30 averaged across three runs against Unsloth UD-Q4_K_XL, and about 8% lower divergence from full precision on agent actions. The authors rated the overall result a match. Their evaluation separates plain code, reasoning and tool actions. Use that distinction when interpreting engine evidence.

**[DwarfStar / ds4](https://github.com/antirez/ds4/blob/d8d7f5e12b2577042f584db5a46c390a43c2b366/docs/QWEN4_35B.md)** offers Qwen4 Q4_K and BF16 as additional deployment references. Its [multi-stage agent QA](https://github.com/antirez/ds4/blob/d8d7f5e12b2577042f584db5a46c390a43c2b366/docs/QWEN4_AGENT_QA.md) is a useful model for testing changes to earlier work, instruction retention and misleading reports. Start with the same Pi harness on each server. Test a native agent separately.

## Compatibility and test order

1. **Existing Infernix GB10.** Run the harness and budget experiments first. The pinned [Qwen4Exp loader](https://github.com/eugene-kamenev/Infernix-dgx-spark-gb10/blob/82500f47316b383ca2175419c96b8d64bdb98427/src/models/qwen4_exp/lora.cpp#L43-L50) accepts only `lm_head` adapters. The three Pi adapters and extracted Swift LoRA target other modules. [Upstream Infernix](https://github.com/Wallawalla47/Infernix/blob/main/docs/lora.md) documents broader support. Check the exact revision and GB10 build before considering a port.
2. **Existing vLLM nightly.** The inspected build `2a092f0c4` has Qwen4 LoRA mappings and the [RadixArk NVFP4 base](https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4) was present. Start with a single client and speculation disabled. Try Harness Hub first using its documented HF tokenizer mode and Chat Completions. Check module coverage, adapter selection, effective template, tool round trips and logs before benchmarking. Test v5's broader target set separately. Live compatibility with this quantization remains unverified.
3. **llama.cpp fallback.** Use one compatible [Qwen4 GGUF](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF) with each standalone adapter in turn. Repeat the same prompts with the adapter disabled. Avoid comparing a base on one engine with an adapted model on another to estimate the adapter's effect.
4. **Separate deployment trials.** Compare the Basalt Standard combination, CURV, Swift and ds4 as resources allow. Record all changed components. Recheck storage and [memory safeguards](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-memory-incidents.md) first. Keep server operation independent of the evaluator.
5. **Custom training only after measuring the remaining errors.** See [Harness Adapters for All](https://huggingface.co/blog/harness-adapters-for-all) and the [TRL training recipes](https://huggingface.co/spaces/trl-lib/trl-recipes/blob/main/recipes/harness-adapters/README.md). Harness Hub trained on 447 hard tasks using four B300 GPUs. A smaller pilot could use supervised Pi demonstrations from separate training repositories. Hold out entire repositories, keep private evaluation tasks out of training and check every effort level independently.

## Record before the first comparison

- Pin the base, adapter revision and file hash, engine build, tokenizer, template, Pi version and tool definitions. Record adapter scale, quantization, KV precision, speculation, cache state, sampler, effort, caps and deadlines.
- Pair exact inputs, including the [random trial marker](../src/spark_eval/tasks.py#L236), and alternate run order. Separate cold and warm cache runs. A matching seed alone does not reproduce an input.
- Keep the original grader and strict scores. Report gained and lost cases, pending judgments, timeouts, scope failures, cost of unsuccessful attempts and time through validation. Include fresh tasks beyond the original 16 fixtures before recommending a new default.
- Follow the [repeat methodology](repeats.md) and [operations guide](operations.md). Keep private traces and workspaces out of tracked summaries. Record inconclusive outcomes and select any new baseline deliberately.
