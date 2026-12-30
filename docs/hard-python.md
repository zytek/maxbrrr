# Hard Python repository tasks

These six jobs use 90 Python source and test files from commit `07673bc`. After verifying the manifest, the loader updates the package, environment variable and command names for maxbrrr. They use existing application entry points. The pinned checkout contains no seeded edits, package metadata, fixture downloads or live credentials. The sandbox supplies the locked Python dependencies separately. The agent adds synchronous pytest tests in new files under `tests/`.

| ID | Assignment | What the probes distinguish |
| --- | --- | --- |
| `repo-py-split-usage` | Repair usage accounting in streaming responses | Counters may arrive before or after a finish frame. Payload changes must invalidate stale evidence without losing earlier consistency checks. |
| `repo-py-prom-labels` | Repair Prometheus metric identity across scrapes | Escaped values, whitespace and order must preserve identity. Duplicate samples and changed series remain ambiguous. |
| `repo-py-occupancy` | Repair HTTP overlap annotations and add peer occupancy | Nested requests can inflate peer counts. Integration over distinct jobs, reannotation and incomplete summary evidence are checked separately. |
| `repo-py-pass-bounds` | Add success probability bounds to quality and efficiency reports | Unequal case sizes, missing results, context rows and trial gaps expose biased pooling or lost uncertainty. |
| `repo-py-seed-pairs` | Add paired transitions across repeat groups | Reordering is harmless. Duplicated seeds, mismatched input evidence, interruptions and missing runs must stay visible. |
| `repo-py-gpu-snapshot` | Migrate nested GPU evidence to flat snapshots | Index order, malformed structures, field privacy, explicit nulls, canonical digest and report dimensions matter. |

## Calibration and interpretation

Each probe receives a synthetic input, with a simulated HTTP transport for the streaming issue or a disposable snapshot for inventory. The controller checks the result against an expected value outside the sandbox. Each issue includes legacy controls, a reference change and a partial implementation that misses a specific edge case. For calibration the reference tests use existing APIs and make a behavioral assertion, so they can run against the original checkout before any solution exists.

These are benchmark assignments. The proposed behaviors do not change production reporting, streaming, timing or inventory APIs. Python tasks exercise selected modules of the pinned tree. They do not certify every historical CLI path or represent an entire release qualification.

## Grader v2 calibration

The occupancy fixture includes an overlapping foreground dispatch with no useful
event. It still has one peer and no useful time. A missing event cannot erase
the dispatch count. Regression tests should assert prerequisites before indexing
results. Mixed assertions and exceptions remain a strict failure with separate
diagnostic counts.
