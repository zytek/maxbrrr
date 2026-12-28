# Repository evaluation v1

The first experiment asks whether a model can locate a problem in a realistic source tree, change behavior and preserve neighboring behavior. Keep the four jobs separate from the historical full suite.

- [x] Fast-forward main to the verified campaign and failure reporting changes.
- [x] Select two maxbrrr issues on 07673bc and two GoAWK issues on v1.34.0. Review the initial proposals for reproducible behavior, neighboring controls and offline feasibility.
- [x] Stage pinned source trees without Git history or grader access. Vendor the Go app with its license and verify it needs only the standard library.
- [x] Check the original, reference and faulty solutions. Independently review prompts, execution isolation, measurement and scoring.
- [x] Pilot on Halogen Qwen4 low. Keep pilot histories separate. Fix ambiguous requirements or grading errors and rerun offline checks.
- [x] Commit and merge the frozen suite. Run both hosts with matching inputs and a fresh seed where available.
- [x] Publish sanitized outcomes, limits and recommended follow-up. Keep patches, traces, host details and launch material local.

## Predeclared scope

| Job | Change | Preserve |
|---|---|---|
| Go test events | Reject misleading event sequences | Legacy valid results and independent timing rules |
| Firmware inventory | Include nested devices | Stable ordering, filtering and privacy |
| GoAWK match | Correct character-mode matching | Default bytes and missing matches |
| GoAWK trimheader | Opt in to trimmed delimited headers | Original data and default behavior |

Use a fresh Pi session per job, stock tools, low requested effort, 300 s per agent and separate verification. The primary metric is strict passes per planned job. A pass requires an allowed implementation change, all challenge checks and all controls. Report missing evidence separately. Compare time through verification for paired passes, and full elapsed time including failed work. Treat a single matched pass across four jobs as exploratory and keep it outside baseline selection. The engine is managed separately by the operator.

## Sources and review

The Python snapshot includes 90 Python source and test files from commit `07673bc489cb00bf3a491d627e4cd1e4046cb9c8`. A digest covers paths and contents before extraction. No Git history, live controller files or credentials enter the candidate sandbox. A small public `reproduce.py` exercises the affected code using standard-library Python. The firmware task supplies stand-ins for the unavailable domain dependency. Its probes exercise the real inventory functions with synthetic device input. This measures a constrained integration surface within the repository.

[GoAWK v1.34.0](../fixtures/repositories/goawk/UPSTREAM.md) is a 41-file vendored source snapshot with its upstream notices and a subset of upstream tests. The release handles Unicode correctly. We deliberately remove one branch to seed that regression. The header feature starts on the intact release. The app requires no external Go modules. The verifier uses the installed local toolchain with the module proxy disabled and explicit vendor mode. File hashes include the module declaration, notices and test sources.

Independent review covered prompt clarity, reachability of acceptance checks, candidate isolation, directory transfer and timing boundaries. It identified a scope gap. Existing test modifications now fail even when the candidate supplies a working implementation. New tests are allowed but are neither run by the hidden grader nor credited as proof. Timeout and truncation outcomes are retained. The grading contract leaves the existing timing protocol and sandbox limits intact.

## Grading

- Start from the pinned base each time. The agent sees the issue, tree and public tests. Expected outputs, reference edits and the evaluator stay outside its workspace.
- Require a real source change. Reject file removal, unexpected paths, pre-existing test edits and unsupported file types. Reapply only permitted source edits to a clean base. Discard Python bytecode and new tests. The sandbox supervisor already enforces bounded copies and rejects unsafe transfers.
- Each behavioral check runs in its own disposable sandbox. The parent compares exact exit code and stdout to expectations stored outside the process. Go compilation and the protected upstream test suite run in separate isolated jobs. A grader infrastructure failure stays unresolved. A deadline on an individual behavior check fails that check.
- Report Pi time, independent grading time and time through verification separately. Cold Go builds and tests have their own metrics. Include setup, grading and failures in suite wall time. Individual checks are correlated and have unequal difficulty. Do not rank models on pooled probe counts.
- Calibration requires the base to pass every control and fail every requested change, the reference to pass everything and a plausible partial repair to fail a designated edge case without breaking controls. Test code and candidate processes never run on the controller.

## Calibration record

The pre-freeze Halogen pilot (requested seed 811) passed three jobs. Its event parser accepted whitespace-only package names. We clarified that requirement, added the reverse missing-package case and included the protected Go tests in validation. The pilot used an earlier grader and is excluded from the comparison.

The frozen offline checks accepted all four reference changes, rejected four untouched trees and caught all four partial solutions. The Linux suite passed 547 tests with one optional upstream checkout absent. Both live runs requested seed 907 with matching input bundles. The endpoint may ignore a requested seed.

## Outcome

[Matched results and follow-up](https://github.com/zytek/maxbrrr-results/blob/main/docs/repository-results-2026-12-27.md) cover the four completed jobs per host and the separate audit of agent-written tests. Halogen passed four and Spark passed three. Keep these exploratory results outside baseline promotion.
