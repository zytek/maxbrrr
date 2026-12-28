# Prompt notes for Pi on Qwen4 and Flash Next

Keep original fixtures and scores when revising a prompt. Give each variant a new fixture hash. Compare the same seed requests, tasks, budget and engine settings. Check the final result with the original grader. An error that changes from unparseable to wrong is still an error.

## What worked locally

**Show the entire response for every branch.** A prompt that showed a full clean review but only a finding for a defective review encouraged bare findings. After giving both complete response shapes, the four-agent queue passed 69/72 on VeloEngine (previously 54/72) and 70/72 on Infernix (previously 67/72). The queue contains 24 attempts at the same Python review per deployment across all three efforts. A gain on one repeated fixture does not establish a general reasoning gain. The [overnight notes](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-overnight-2026-12-25.md) describe the isolated intervention.

Example for a new review harness, adapted to the requested schema.

> Review the listed files without modifying them. Report only reproducible violations of the stated contract. Use one finding per root cause. Return one JSON object. If clean, return `{"verdict":"clean","findings":[]}`. Otherwise return `{"verdict":"defects","findings":[{"file":"...","line":1,"evidence":"...","trigger":"...","expected":"...","actual":"..."}]}`. Replace placeholders with evidence. Check keys and types before replying. Omit Markdown fences.

**Append turns when possible.** Keep stable instructions, tools and source material in the same order. Put changing material at the end. When continuing a conversation, preserve the actual chat history and append new messages. In four near-261K VeloEngine contexts, asking a new question by editing the document message cost 917 s while a new chat turn cost 3.07 s. This result used short answers. Reuse depends on the engine, configuration and scheduling. Never carry sensitive context across users.

**Treat effort as a template setting.** On this Infernix build, Qwen4 medium maps to high and Flash Next high maps to xhigh. VeloEngine also logs Flash Next high as xhigh. For Flash Next start with low when missed tasks are expensive, and medium when latency matters. Check actual output length, timeouts and errors. The model can generate more reasoning on low.

## Prompts to test separately

- For tools, copy opaque identifiers byte for byte from the latest successful read. Check the target path and argument types. When a call fails, identify the error and change the next call. Record whether the error is in the call envelope, the argument value or the command it executes.
- For repairs, name the editable paths, state the behavior that must stay unchanged, add a small failing regression case and verify the fix. Where concurrency matters, prefer an explicit synchronization signal over arbitrary sleeps.
- For investigations, reproduce a small boundary case first. Keep generated checks within the sandbox budget. Avoid materializing large collections or unbounded iteration. The sandbox stays enforced independently.
- For long tasks, make the completion criterion observable. Include commands actually run and any unverified assumptions. Keep output concise, and budget separately for reasoning, tool results and the final reply.

## External leads

See [Improving Pi reliability on Qwen4 and Flash Next](pi-reliability-2026-12-26.md) for adapter comparisons, engine compatibility and a proposed test order.

The [Qwen4 model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) documents reasoning retention. Verify what the Pi bridge and server preserve on tool turns before comparing it. The [Flash Next card](https://huggingface.co/Qwen/Qwen3.8-Flash-Next) warns about retry costs. [Hugging Face's Pi harness adapter](https://huggingface.co/blog/qwen4-harness-adapters) specifically targets Qwen4 agent efficiency. Its authors report 21% fewer generated tokens per solved attempt for adapted high compared with base low on SWE-bench Pro Hard. Treat it as a different model. A future comparison needs compatible weights and a matched base model in the same engine and quantization. No adapter is applied to these runs.

## Qwen4 prompt trial results

Five requested seeds, low effort, DRY off, text mode. The full suite includes 20 repairs across five repetitions. Only the TypeScript repair in the shorter queue requires edits.

| Variant | Full | Repairs | Four-agent queue | Scope violations full / queue |
|---|---:|---:|---:|---:|
| Original | 55/80 | 12/20 | 52/60 | 1 / 0 |
| General verification reminders | 52/80 | 4/20 | 34/60 | 10 / 14 |
| Explicit writable paths | 52/80 | 12/20 | 44/60 | 0 / 0 |

The general variant asked for reproduction and a regression-first workflow where requested, plus independent probe verification on reviews. In 14 queue cases Qwen4 modified the supplied TypeScript test despite the single-file rule. The narrow variant changed only repair prompts, enumerated writable paths and suggested inline checks. It preserved the original review prompts. One queue attempt failed the TypeScript toolchain preflight. There was substantial variation even on unchanged review prompts. Avoid attributing the overall score movement entirely to the instruction.

Prefer a narrow file contract when scope matters. For example, “Edit only config.ts. Leave test_config.ts unchanged. Run the existing tests. Use an inline command for additional checks.” Specify a separate regression file only where it is allowed. For the Go task the scoped version passed only once out of five. A useful next test would ask for a deterministic minimal reproduction without giving the model the answer.

On the first two seeds the complete JSON variant had 23/32 full passes versus 22/32 originally, and 19/24 queue passes versus 22/24. Qwen4 had zero malformed review responses in the five original low runs. The large Flash Next formatting benefit did not transfer to Qwen4. The additional bounded-check reminder achieved 22/32, with no demonstrated accuracy advantage.

## Long sessions

Keep the context ceiling high and start with the request, relevant paths and the command that verifies the result. Add a specific module or log excerpt when needed. For example, “Start with config.ts and the failing test output below. Read other files if needed. Edit only config.ts. Run the existing tests and report what changed.” This is a suggested workflow. We measured the cost of large extra inputs, not this exact wording.

In the [120K trials](https://github.com/zytek/maxbrrr-results/blob/main/docs/gb10-day-results-2026-12-25.md#can-a-larger-time-budget-recover-120k-jobs), the first tool call alone sometimes took several minutes. At four VeloEngine clients, six attempts reached no tool before the 300-second deadline. Check first-tool latency, active clients and cache reuse before rewriting instructions to address timeouts. Reducing concurrency or increasing the timeout helped here. Neither fixed every failure.
