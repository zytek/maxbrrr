# Development

Keep linked checkouts in the main repository's `.worktrees/`. Use uv and the project lock. Run `uv run ruff check`, `uv run ruff format --check`, `uv run ty check src` and `uv run pytest` before merging. Review changes to timing and sandbox boundaries independently.

Ordinary tests must be offline. Use simulated endpoints and temporary history. Never start, replace or reconfigure an inference server from the evaluator. Coordinate live work with other GPU users. Never run generated code outside isolation.

Version measurement or scoring changes. Keep failed attempts and original histories, mark absent evidence explicitly and require deliberate baseline selection. Track only sanitized summaries. Keep secrets, workspaces, patches and raw logs private. Update the design and operating notes with behavior changes.
