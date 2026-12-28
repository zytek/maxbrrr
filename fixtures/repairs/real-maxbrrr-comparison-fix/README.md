# Pinned maxbrrr speed comparison repair

This is a manual extraction from this repository for confirmation runs.
The starting revision is `7b914ff997d3f0cfbd8ffd87ae4077e560c9db4b`.
The reference repair and regression test come from
`449bb3799163aadf2a887159a63124ac69ec7046`.

Both versions use `fmt` and the per-pair loop in the historical `history.py` module.
The reference also uses that revision's `pair_issues`. This extraction
accepts already matched speed-v1 pairs, removes run metadata, headings and
protocol guards, substitutes a small dataclass for the validated attempt
record and formats the result with Ruff. It excludes unrelated changes to
promotion and runtime provenance.

The visible unittest cases adapt the thresholds and failed outcome from
`tests/test_records.py::test_compare_excludes_mismatches_and_buffered_decode`.
The hidden early-stop case adapts `test_incompatible_rows_are_never_promoted`
from the same file. A drop from 512 tokens to one in 0.1 instead of 5 seconds
produced a spurious −98.0% wall-time delta even with unchanged finish reason.
Additional cases isolate changed finish, missing output usage with valid TTFT,
input and cache mismatch, workload flags and the inclusive 90% boundary.

Run `uv run --locked pytest tests/test_real_repair.py` from the project root.
It checks the broken excerpt, the adapted reference patch and a partial repair
through the sandbox. Only the prompt and workspace are candidate-facing.
