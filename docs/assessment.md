# Explain saved Pi grades

The `assessment-v1` projection is offline. It reads a v1 result and never executes candidate code, calls an endpoint or rewrites history. Pi reports include the breakdown. Run the separate commands to assess existing files.

```sh
uv run brrr assessment report RUN_ID
uv run brrr assessment report RUN_ID OTHER_ID --citations --format csv
uv run brrr assessment report RUN_ID --format html --save .local/detail.html
uv run brrr --root ../maxbrrr-results assessment december
uv run brrr --root ../maxbrrr-results assessment december --archive .local/assessment/december --format json
```

The archive is a directory shaped like a data root. `results/<id>.json` contains the original saved records. Optional `.local/tasks/<id>/<case>.<trial>/answer.txt` contains private text for static analysis tasks. Keep it outside tracked history. Select the matching fixture revision with the global `--root`. The December command reads the [results checkout](operations.md#using-a-separate-data-checkout) ledger alone by default. Give it the selected 15 result records from the Spark's private `.local/night1` to import all three cohorts into a separate assessment. It checks IDs, original suite, seeds, profile, effort, order, counts and fixture fingerprints before grouping. These cohorts include different host cache sizes and are historical diagnostics only.

Markdown and HTML summarize strict successes and individual requirements. CSV and JSON expose each result, reason, evidence origin, original status, run ID and source-record digest. Use `--save` for a new file. Unavailable evidence stays unknown. A failed parse prevents interpreting the grader's dependent checks, including apparently successful no-false-positive checks. Functional repairs count the checked behavior and existing tests independently of a required red/green regression. A rejected edit scope blocks that assessment. Pending judgments remain unresolved.

With `--citations` or the archived December cohort, the projection checks the fixture and answer digest, replays the original static grader and requires agreement with saved checks and review counts. Known review witnesses are matched by trigger and expected and actual output, independent of citation, and deduplicated by defect. For an in-scope failed submission with valid format, each quote must occur exactly once in the specified pristine file. Change only the cited line numbers in memory and require every original check to pass. The `line_only_recovery` diagnostic never upgrades the strict result. No answer text appears in the assessment.

The original ledger has 55/80, 65/80 and 74/80 passes on Qwen4 low, Flash medium and Flash low respectively. The private evidence replay recovered six, three and zero line-only cases. The absence of a recovery row can indicate zero eligible failures. Inspect `answer_replay` coverage and missing evidence before making a claim.

For new Go cancellation repairs the isolated job broker also records fixed and original
test outcomes from the same verifier executions. The `go_regression_v1` reason identifies
missing tests, failures on the fix, and tests which pass, panic, time out or give
inconclusive evidence on the original. These are diagnostic labels from test output.
The frozen verifier still decides strict red/green. No extra candidate execution is
needed. Historical results without this evidence retain their boolean check.

## Single finding without the review wrapper

With `--citations`, the `bare_finding_v1` diagnostic is available for strict format failures on defect reviews with verified scope and saved evidence. The answer must be exactly one valid finding with the original field types and no duplicate or extra keys. Replay places it inside a defects review and runs the unchanged verifier. The diagnostic passes only if every check then passes. It cannot change a line number, add missing findings or satisfy the original format requirement. The stored answer, strict result and eligibility remain unchanged. Other malformed answers can go to [blind review](adjudication.md).

## Go cancellation grading v2

The revised task asks for the entire regression test, including subtests, to
finish with an assertion on the original worker within two seconds. It advises
leaving scheduling margin. The verifier measures the interval from the Go JSON
parent run event to its terminal failure with nanosecond precision. Compilation
and package startup precede this interval. Parallel subtests are included even
when Go reports zero elapsed for the parent. A separate seven-second binary
watchdog bounds hangs. Missing or contradictory timing cannot earn credit.
A panic, skip, build failure, missing test or package failure alone cannot
substitute for the requested assertion.

Read `go_regression_v2` and the separate `go_original_s_v2` and
`go_fixed_s_v2` intervals when available. `original_late` records a test
which reached failure after the deadline. `original_timeout` records a
watchdog expiry. The repair still has to pass the unchanged behavior checks
and the added test must also pass on the repair. Candidate execution stays
inside the disposable guest verifier.

Both the prompt and grading changed. The new fingerprint includes the timing
helper. Start new paired runs. For exact v1 replays use the original checkout
and its private bundle. December ledger verification alone pins the original
Go digest. Static assessment of historical records still reads v1 outcomes.

## Review JSON after commentary

With `--citations`, `trailing_review_v1` checks a narrow question for a failed
review or clean check. Would a single trailing JSON object satisfy every original
check on its own? It requires an in-scope format failure and the same verified
answer, fixture and grade replay as the other diagnostics.

The first opening brace must begin the object on a new line after prose.
The object must consume the remainder except JSON whitespace. The check abstains
on multiple objects, duplicate keys, fences, malformed or ambiguous structure
and pending findings. It never searches later in the text for a better answer,
repairs a field or combines this with another recovery. A pass describes the
object alone. The prefix may contain conflicting claims. Review the whole
answer before judging semantic quality. Strict grades remain unchanged.

## Scope rejection and tool decisions

New rejected Pi workspaces record `scope_rejection_v1` in the attempt outcomes.
The sorted tags distinguish unexpected files, nonregular entries, multiple links,
oversize files, invalid encoding, missing originals and protected-file changes.
They contain no proposed filenames or file contents. The same rules still block
repair grading. A private patch can omit rejected entries and cannot prove that
the workspace was clean. Older records and failures before collection may have
no tags. Treat their causes as unknown.

Use `brrr repeat report RUN1 RUN2` on a set of `tool-decisions` runs.
The v1 breakdown separates an incorrect response after correctly avoiding an
action from a proposed call, a call count failure, an invalid tool envelope,
a byte mismatch and other argument errors. It reports one primary reason per
failed decision. An invalid tool envelope can mean a missing ID or wrong call
type. No tool executes in this suite. Inspect the error count separately from
unresolved transports. For reviewed runs the repeat report also validates
preflight order, dependency chains and totals and separates failed replies from
skipped probes. Preflight stays outside scored time.

With `--citations`, `visible_quote_v1` checks each well-formed, in-scope
citation against a 1-based line and trimmed text in the visible fixture.
The check uses no hidden expected answer. Evidence and original checks must
still verify before it is reported. It cannot determine whether the cited
line caused the defect. An empty list has no citation to check. A malformed
answer has no reliable claims to verify. Failed scope checks include their
recorded category when present.
