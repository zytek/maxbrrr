# GoAWK integration tasks

The hard suite uses the [same pinned GoAWK application](../fixtures/repositories/goawk/UPSTREAM.md) as the original repository experiment. Its 41 files include all production packages, public tests and upstream notices. No external modules, module downloads or code generation are needed. Keep the fixture untouched. The evaluator verifies the manifest before applying issue-specific changes in a temporary directory.

Three features start from the pinned release. The other three jobs introduce multiple related regressions in a disposable copy. Those regressions are synthetic and do not describe bugs in the upstream release.

| Task | Kind | Main difficulty |
| --- | --- | --- |
| `repo-go-captures` | Feature | Parse, resolve, compile and execute a third array argument to match. Return capture metadata in byte and code point modes. |
| `repo-go-fpat` | Feature | Implement a new special variable while preserving lazy record snapshots, numeric strings, getline and input mode precedence. |
| `repo-go-quoteall` | Feature | Round-trip an output option through the CLI and runtime assignment. Encode both print arguments and rebuilt records. |
| `repo-go-fields` | Repair | Restore field separator snapshots and regex boundary behavior across records, split and paragraph input. |
| `repo-go-substitute` | Repair | Preserve lvalue types and original spacing when substitutions miss. Handle escaped and literal replacements consistently. |
| `repo-go-arrays` | Repair | Replace and clear arrays correctly through aliases, nested calls and composite indices. |

## Evaluation

Every job uses a fresh tree. The behavioral checks build the application, run its protected Go tests and compare CLI output and exit status to external expectations. Examples include distinguishing absent captures from participating empty groups, reassigning the field pattern between input and first field access, and applying a substitution to a nonexistent field. A job must meet every requirement and retain existing behavior.

Author tests through the public interpreter or parser API already present in the starting tree. For example, a test may execute an AWK program with `interp.Exec`, fail on an unexpected execution error and compare the resulting output to a literal expected value. Referencing a newly added Go field directly can prevent the original tree from compiling and will not demonstrate a failing assertion. Use `go test -mod=vendor ./...` in the isolated workspace.

The calibration code in [repo_hard_go.py](../src/maxbrrr/repo_hard_go.py) keeps reference edits, representative tests and partial solutions outside the agent workspace. Every partial solution targets a particular challenge while preserving the controls. The finite probes exercise public behavior. They do not prove all integration details, such as every disassembler output or interpreter reuse scenario.

## Grader v2 calibration

Keep the pinned tree unchanged. The substitution reference restores the injected
regressions and also corrects the compiler's writeback to NF on a miss. Test both
sub and gsub, including a successful write that keeps the same field count. An
unmodified upstream compiler must fail the miss controls. An implementation that
simply suppresses all NF writes must fail the hit controls. Field splitting keeps
GoAWK's character splitting for the empty string and empty regex literal. A
nonempty nullable regex still ignores zero-width matches. Earlier prompts left
the empty-regex case ambiguous.

Keep subtest discovery independent of prerequisite assertions. Return from just
the failed subtest or use independent top-level tests. Missing descendants are
diagnostic evidence and still fail the strict identity rule.
