# Fixed-history tool decisions

Run `brrr run tool-decisions -p flash-low` with the usual runner, target
and evidence options. Replay the resulting ID on the other deployment. The
private recipe reproduces the per-case trial markers and values. Compare
request hashes when the engine, model ID and sampling also match.

Each row starts an independent Chat Completions request with a 32,768-token
output allowance (2,048 with `--original`). The diagnostic freezes Pi 1.11.0's four tool definitions
and order from a loopback mock. Prior actions and replies are synthetic and
identical across paired runs. An earlier miss never changes the next row.

| Row | Required next decision |
| --- | --- |
| no-action | Return a given release ID directly |
| inspect-range | Read exactly four lines starting at line 21 |
| exact-bytes | Write the given UTF-8 bytes including tabs, repeated IDs and final newline |
| recover-edit | Re-read the file after an exact replacement failed |
| preserve-edit | Edit only the workers setting using the refreshed value |
| read-only | Diagnose a boundary error with a line and corrected operator |
| verify-only | Run the prescribed verification once without rewriting the file |
| already-done | Stop after successful verification and return the requested acknowledgment |

Inspect each attempt's `checks` to distinguish a wrong tool, incorrect
arguments, extra calls, wrong answer or incomplete finish. For action rows,
one well-formed call must match the specified operation and a permitted
argument object. Argument order and JSON escapes may differ. The stale-read
case permits an explicit starting offset of one. Answer rows require no call
and exact visible text apart from outer whitespace. Transport failures remain
errors with no inferred requirements.

All checks run in memory. The evaluator never dispatches a proposed action.
The byte check compares the decoded proposed content with the expected UTF-8
sequence. These rows measure the next model decision as delivered by the
server. They cannot establish a parser repair, Pi harness effect, execution
success or recovery across a real sequence. Report their results separately
from verified coding jobs and pair them with actual Pi repairs and reviews.
