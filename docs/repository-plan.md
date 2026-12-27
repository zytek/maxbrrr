# Repository evaluation v1

The first experiment asks whether a model can locate a problem in a realistic source tree, change behavior and preserve neighboring behavior. Keep the four jobs separate from the historical full suite.

- [x] Fast-forward main to the verified campaign and failure reporting changes.
- [x] Select two spark-eval issues on 912899d and two GoAWK issues on v1.34.0. Review the initial proposals for reproducible behavior, neighboring controls and offline feasibility.
- [ ] Stage pinned source trees without Git history or grader access. Vendor the Go app with its license and verify it needs only the standard library.
- [ ] Check the original, reference and faulty solutions. Independently review prompts, execution isolation, measurement and scoring.
- [ ] Pilot on Halogen Qwen4 low. Keep pilot histories separate. Fix ambiguous requirements or grading errors and rerun offline checks.
- [ ] Commit and merge the frozen suite. Run both hosts with matching inputs and a fresh seed where available.
- [ ] Publish sanitized outcomes, limits and recommended follow-up. Keep patches, traces, host details and launch material local.

## Predeclared scope

| Job | Change | Preserve |
|---|---|---|
| Go test events | Reject misleading event sequences | Legacy valid results and independent timing rules |
| Firmware inventory | Include nested devices | Stable ordering, filtering and privacy |
| GoAWK match | Correct character-mode matching | Default bytes and missing matches |
| GoAWK trimheader | Opt in to trimmed delimited headers | Original data and default behavior |

Use a fresh Pi session per job, stock tools, low requested effort, 300 s per agent and separate verification. The primary metric is strict passes per planned job. A pass requires an allowed implementation change, all challenge checks and all controls. Report missing evidence separately. Compare time through verification for paired passes, and full elapsed time including failed work. Treat a single matched pass across four jobs as exploratory and keep it outside baseline selection. The engine is managed separately by the operator.
