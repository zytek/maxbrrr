"""Explicit allowances for the two-worker hard repository comparison."""

from dataclasses import dataclass

from .domain import Run, Value

VERSION = "repository-c2-v1"
KEYS = ("repository_budget", "pi_request_limit", "thinking_budget_tokens")


@dataclass(frozen=True)
class Budget:
    timeout: int
    requests: int
    output: int
    thinking: int

    def settings(self) -> dict[str, Value]:
        return {
            "repository_budget": VERSION,
            "concurrency": 2,
            "timeout_s": self.timeout,
            "pi_request_limit": self.requests,
            "pi_output_limit": self.output,
            "thinking_budget_tokens": self.thinking,
        }


def resolve(effort: str, timeout: float | None = None, trials: int | None = None) -> Budget:
    if effort not in ("low", "high", "xhigh") or trials not in (None, 1):
        raise ValueError("Repository C2 requires one trial and low, high or xhigh effort.")
    budget = Budget(1200, 96, 32768, 24576) if effort == "xhigh" else Budget(600, 64, 16384, 12288)
    if timeout is not None and timeout != budget.timeout:
        raise ValueError("Repository C2 timeout must match the selected effort.")
    return budget


def check_context(budget: Budget, context: Value):
    if type(context) is not int or context // 4 < budget.output:
        raise ValueError("Insufficient context for the repository C2 reply allowance.")


def changes(run: Run) -> list[str]:
    """Explain only recorded differences. Never infer engine enforcement from a request."""
    notes = []
    observed = run.evidence
    if run.settings.get("repository_budget") == VERSION:
        settings = run.settings
        launch = observed.get("thinking_budget")
        baseline = f"{launch:,}" if type(launch) is int else "unknown"
        notes.append(
            "Repository C2 · two independent tasks instead of one to measure concurrent throughput."
        )
        if settings.get("reasoning") == "xhigh":
            notes.append(
                "Xhigh · 600 → 1,200 seconds and 64 → 96 requests per task. "
                "The original limits stopped long investigations on both hosts."
            )
        total = settings.get("pi_output_limit")
        thinking = settings.get("thinking_budget_tokens")
        total_label = f"{total:,}" if type(total) is int else "unknown"
        thinking_label = f"{thinking:,}" if type(thinking) is int else "unknown"
        notes.append(
            f"Per reply · baseline total 16,384, requested total {total_label}. "
            f"Launch thinking allowance {baseline}, requested thinking ceiling "
            f"{thinking_label} within the total. "
            "Matched requests keep the same allowance on both hosts. Server enforcement unverified."
        )
    dry = observed.get("recipe_dry_multiplier")
    if type(dry) in (float, int):
        before = observed.get("baseline_dry_multiplier")
        if type(before) in (int, float) and before != dry:
            reason = {
                "exact-copy-regression": "avoid exact-copy failures in tool and session outputs",
                "matched-control": "compare matched sampling settings",
                "operator-experiment": "operator experiment",
            }.get(str(observed.get("dry_change_reason")), "reason unavailable")
            notes.append(f"DRY multiplier · {before} → {dry} · {reason}.")
        else:
            notes.append(f"Launch DRY multiplier · {dry}. No change inferred.")
    return notes
