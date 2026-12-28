# Offline HTML reports

From the checkout, run `uv run brrr history` to find saved IDs. Pass one ID to inspect a run or two IDs to compare A (reference) with B (candidate). The viewer uses the selected root's `results/*.json`. It never needs a live endpoint, private logs, judge packets or saved patches.

With [maxbrrr-results](operations.md#using-a-separate-data-checkout) beside this checkout, try the two archived Qwen4 runs with the same Python grader.

```sh
uv run brrr --root ../maxbrrr-results html 20261223T193958Z-11f02c8a2f0e
uv run brrr --root ../maxbrrr-results html 20261223T193958Z-11f02c8a2f0e 20261223T194000Z-2cecd27938e5 \
  --output .local/qwen4-example.html
```

Open the printed file in a browser. Each HTML file stands alone. The charts use CSS and native controls without JavaScript, remote fonts or external assets. The default destination is `reports/RUN.html` or `reports/A-vs-B.html`. Use a new filename to regenerate. Existing files are preserved.

## Reading a comparison

1. Check the protocol, engine, concurrency, warnings and coverage on both cards. The cards summarize the complete runs. The matched counts below them cover only aligned cases. Review every changed dimension in the expanded comparison before drawing conclusions.
2. Inspect losses, gains and unresolved attempts. In the example, high passed 12/13 and low passed 10/13. Low lost three cases and gained one. Its median paired wall time was 5.2% shorter across nine shared successes, with a wide range. This historical sample has unknown cache reuse and cannot establish a preferred configuration.
3. Switch chart tabs to compare wall time, generated tokens, throughput and other available metrics. Charts start at zero and use one scale per metric. Values are per attempt. Pi throughput includes agent work until settlement. Time with checks also includes verification. HTTP end-to-end throughput and eligible client decode throughput measure different intervals. A chart requires values on both sides. A missing value never becomes a zero.
4. For parallel runs, inspect the HTTP intervals in the timeline. Gaps can include tool execution. Overlapping client requests alone cannot establish GPU concurrency. Across different widths use the dedicated foreground comparison in the evidence section. Ordinary per-case pairing requires equal width.
5. Expand the individual run sections for all trials, failed checks, hardware, software, firmware and observed runtime evidence. Charts use at most the first 80 eligible rows. A very large evidence section uses scrollable plain text to keep browser memory manageable. Saved history remains unchanged.

The same [measurement exclusions](history.md#measurement-eligibility) apply to the CLI and the charts. Single-run plots describe successes. Paired plots require successful cases eligible for wall-time comparison. The detailed table can still show individual eligible metrics such as first-token latency on a changed stop. Validation, missing evidence and profile conflicts limit conclusions even when measurements appear.

## Sharing

Generate reports only from reviewed, sanitized run records. The viewer escapes markup and blocks external resources. It is not a redaction tool. Reports include machine details, profile names and configuration evidence. Keep private examples under `.local/`. Review content before distribution. The command performs no upload. Native upstream summaries and private judge records stay outside the local comparison format.
