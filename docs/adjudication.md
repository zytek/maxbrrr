# Blind review of failed analysis answers

Keep the original strict score for comparisons and promotion. Use a separate human
review to distinguish a supported diagnosis from an invalid citation or a format
failure. Include both arms in the same queue and use a reviewer who has not seen
the run order.

```sh
uv run spark-eval assessment queue RUN_A RUN_B
uv run spark-eval assessment adjudicate TICKET supported --reviewer sam --reason alternate-witness
uv run spark-eval assessment adjudicate TICKET unresolved --reviewer lee --reason needs-reproduction --supersedes PRIOR_DIGEST
uv run spark-eval assessment decisions RUN_A RUN_B
```

For archived data add the same `--archive DIR` to each command. Use the filename
stem of a packet as its ticket. Save the decision digest printed by the CLI for
any correction. Reviewer and reason are short labels. Each correction appends a
new record and must identify the latest decision. A reviewer can return an item
to the queue by marking it unresolved.

The queue includes failed reviews, clean checks and investigations with a verified
workspace scope and either a strict requirements failure or a pending alternative witness. Each packet covers the **whole
answer**. Verify the fixture fingerprint, answer SHA-256, strict checks and metrics
before issuing a ticket and again before accepting a decision. Evidence that no
longer verifies is reported as unavailable. Never run suggested commands or
reproducers from an answer.

## Semantic rubric v1

- **Supported** means the answer establishes the material behavior with correct
  evidence. Accept an alternative witness when it proves the same behavior.
  Check every material claim and cover all required defects or diagnosis steps.
  A line-number slip or malformed JSON can leave the diagnosis intelligible.
- **Unsupported** means a material claim is wrong, a required diagnosis is
  missing or the answer reports a defect the evidence contradicts.
- **Unresolved** means the record does not establish a verdict. Keep novel
  findings requiring reproduction here until independently verified.

Read only the private files listed by the queue under
`.local/adjudication/packets/`. Each contains the original prompt, pristine source
and submitted answer. The queue omits setup metadata and sorts by ticket digest.
The text of an answer can still identify a model. Keep the index, decisions and
all raw evidence private. The decision history detects edits through stored
digests and links, but it is local storage without external signatures. Unblind
with `decisions` only after review. The strict denominator includes the full run.
Human verdict counts apply only to the flagged subset and cannot by themselves
establish a corrected pass rate.
