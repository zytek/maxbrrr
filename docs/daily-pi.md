# A daily Pi workflow for the Spark

Use Qwen4 low for the first pass. Give each job a clear boundary and a cheap
way to prove completion. Reserve xhigh for a second opinion where getting one
more diagnosis right is worth a wait. The [campaign](https://github.com/zytek/maxbrrr-results/blob/main/reports/2026-12-27-findings.md)
measured small, bounded tasks. The suggested prompts below adapt those lessons
to day-to-day work. They have not themselves been A/B tested.

## Which setup to pick

| Work | Starting point | Check before accepting |
|---|---|---|
| A focused repair with tests | Qwen4 low | Run the exact test, confirm it actually executed, review the diff and untracked files. |
| A tricky investigation | Qwen4 low, then a fresh xhigh opinion if needed | Verify the cited operation and reproduce the trigger. In the main set xhigh solved 18/20 investigations versus 14/20. |
| Many independent jobs | Qwen4 low for throughput, xhigh if a missed review is expensive | Separate workspaces. The four-client queue covered just three task types. Recheck uncertain answers before merging. |
| A Flash deployment with multiple clients | Trial DFlash2 alongside a retained MTP reference | Require stable task-level gains and no new critical misses. Keep exact tool and clean-review checks. |
| Machine-consumed review | Flash with a review-only schema and a strict parser | Recheck every claim. A valid object can still contain a false positive. |
| Whitespace-sensitive edits or exact bytes | Deterministic writer plus a byte comparison | Five original Qwen4 decisions used the expected tool yet changed the requested bytes. The two Flash setups each got 5/5 byte decisions, a small sample. |

Use the [Qwen4](../research/qwen4-infernix-82500f47.toml) and
[Flash](../research/flash-infernix-82500f47.toml) research records for these
specific builds and templates. Qwen4 medium maps to high here. Flash high maps
to xhigh. A larger thinking budget applies to each reply. A long tool loop can
spend it repeatedly. Check actual effort, wall time and tool traffic after an
engine update. The five-minute benchmark deadline is a test constraint.

## Prompts to adapt

### A single repair

> Fix [observed failure] in [file]. Preserve [invariant]. You may edit only
> [allowed paths]. Use a temporary directory outside the repository for
> experiments. Reproduce the smallest failing case. Write a regression test
> named [exact name], show it fails on the original for the expected reason,
> then run [exact verification command] on the fix. Confirm the named test
> ran. Before finishing, check the diff and untracked files. Report the
> behavior changed, tests run and remaining uncertainty.

For a timeout bug specify the full time boundary, including scheduling,
subtests and cleanup. Leave margin. A plausible test name can compile and
still miss the verifier's exact test selector. A file left behind after a
local reproduction can fail the scope check even when the repair works.

### A second opinion

> Review [snapshot] independently. Reproduce [symptom] on an input that
> satisfies [contract]. Identify the first operation that makes the result
> incorrect. Give its relative path, 1-based line and exact trimmed source
> line. Include the input, expected result and observed result. Check the
> quote against the file again. If evidence is insufficient, state what
> remains unverified. Do not edit the workspace.

Start this in a fresh session with the relevant source and failing evidence.
Avoid biasing the reviewer with the first agent's conclusion. Keep the two
attempts under a combined deadline. The visible citation check is promising
on saved runs. We have no live evidence for a general automatic retry policy.

### A review that feeds a script

> Review [file] for reproducible violations of [contract]. Leave the workspace
> unchanged. Report one finding per distinct root cause. Exclude inputs that
> violate preconditions. For each finding use the 1-based line of the faulty
> operation and quote that line exactly, trimming outer whitespace. Give a
> concrete trigger and expected and actual output as strings. Reply with one
> JSON object and no surrounding text. If there are no defects, use
> `{"verdict":"clean","findings":[]}`.

The exact tested [response format](pi-review-response-format.json) wraps
the review schema for a compatible Chat Completions endpoint. The tested
`schema` treatment sends this as `response_format` only for review requests
with tools. It leaves compaction and other tasks alone. Check the server
accepts it and that tool calls still work. For a prompt-only trial, append
the tested example below in place of server-side constraints.

```text
Examples of complete JSON responses for an unrelated file. Use only evidence from your own review.
{"verdict":"clean","findings":[]}
{"verdict":"defects","findings":[{"file":"sample.txt","line":2,"evidence":"return 7","trigger":"sample","expected":"8","actual":"7"}]}
```

## Harness checks worth trying

* **Protect read-only work in the harness.** Limit tool permissions and file
  access. Reject an unexpected proposed action before dispatch. Look at
  the tool envelope, arguments and response text separately.
* **Verify the action.** Read back exact bytes and compare to the intended
  content. For a stale edit, require a fresh read before retrying. Never
  replay a completed write merely because the final answer was malformed.
* **Verify the diagnosis.** Parse the complete response, reject extra text
  or duplicate keys and verify quoted lines against an allowed file list.
  A quote can be exact and point to a later symptom. Review plausible
  alternatives and extra claims before accepting the whole answer.
* **Keep a retry cheap.** If the issue is purely formatting, try asking for
  the same findings in the required shape without tools. Measure that
  intervention separately. The saved-answer diagnostic never silently
  strips prose from production answers.
* **Change one variable at a time.** Compare on paired bundles with the same
  deadline and surface treatment exposure. Include clean controls, cost per
  confirmed pass, errors and lost cases. Evaluate a LoRA only after the
  harness control, on unseen repositories and without training on these
  fixtures. No adapter was measured here.

These are operating recommendations. The benchmark has not changed the
user's Pi configuration, deployed a retry router or promoted a baseline.
