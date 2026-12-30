"""One versioned allowance for quality runs, independent of effort and queue width."""

from contextlib import contextmanager
from contextvars import ContextVar

from .domain import Attempt, Run, Value

VERSION = "quality-v1"
KEYS = ("quality_budget", "pi_request_limit", "thinking_budget_tokens")
TIMEOUT = 1200
REQUESTS = 96
OUTPUT = 32768
THINKING = 24576
PROBES = ("agent-probe", "tool-decisions")
DIAGNOSTICS = ("speed", "stability", "foreground", "parallel-speed", "context-curve")
_direct = ContextVar("quality_direct", default=False)


def settings(*, agent: bool, thinking: bool = True) -> dict[str, Value]:
    limits: dict[str, Value] = {"quality_budget": VERSION, "timeout_s": TIMEOUT}
    if agent:
        limits.update(pi_request_limit=REQUESTS, pi_output_limit=OUTPUT)
    else:
        limits["limit"] = OUTPUT
    if thinking:
        limits["thinking_budget_tokens"] = THINKING
    return limits


def require_dry_off(engine: str, model: str, multiplier: object):
    """The local Qwen4 Infernix baseline requires affirmative launch evidence."""
    if (
        engine == "infernix"
        and model == "qwen4"
        and (type(multiplier) not in (int, float) or multiplier != 0)
    ):
        raise ValueError("Qwen4 Infernix requires verified DRY multiplier zero.")


def check_context(context: Value):
    if type(context) is not int or context // 4 < OUTPUT:
        raise ValueError("Insufficient context for the unified Pi reply allowance.")


def configure_probes(suite: str, attempts: list[Attempt]):
    if suite in PROBES:
        for attempt in attempts:
            attempt.cap = OUTPUT


@contextmanager
def direct_requests(enabled: bool):
    """Scope overrides to timed direct requests. Leave preflight and calibration alone."""
    token = _direct.set(enabled)
    try:
        yield
    finally:
        _direct.reset(token)


def apply_direct(payload: dict):
    if _direct.get() and payload.get("chat_template_kwargs", {}).get("enable_thinking"):
        payload["thinking_budget_tokens"] = THINKING


_BUDGET_FIELDS = {"vllm": "thinking_token_budget", "spark-cu": "thinking_budget"}


def wire_budget(payload: dict, engine: str):
    """Translate after bounding compaction. Retain the canonical spelling in run settings."""
    key = _BUDGET_FIELDS.get(engine)
    if key and "thinking_budget_tokens" in payload:
        payload[key] = payload.pop("thinking_budget_tokens")


def direct_overrun(request: dict, counts: dict) -> bool:
    return _direct.get() and exceeds_reply(request, counts)


def exceeds_reply(request: dict, counts: dict) -> bool:
    """Compare reported single-reply usage only. Absent usage is not a measured zero."""
    cap = request.get("max_tokens")
    return type(cap) is int and (counts.get("output_tokens") or 0) > cap


def reasoning_excess(request: dict, counts: dict) -> int:
    # Forced-close tokens can be included by the engine. Preserve the reply and
    # require independent verification before accepting it as a matched budget.
    cap = request.get("thinking_budget_tokens")
    if cap is None:
        cap = next((request[k] for k in _BUDGET_FIELDS.values() if k in request), None)
    return max(0, (counts.get("reasoning_tokens") or 0) - cap) if type(cap) is int else 0


def previous(suite: str, agent: bool) -> dict[str, int]:
    """Original staged-v1 limits, including the selected 32K application controls."""
    if suite in PROBES:
        output = 2048
    elif suite in ("application", "application-single", "width-app"):
        output = 32768
    else:
        output = 16384 if agent else 8192
    limits = {"time": 90 if suite in (*PROBES, "sessions") else 600, "output": output}
    if agent:
        limits["requests"] = 64
    return limits


def track(run: Run):
    """Compare like units. A partial maximum can prove a breach but cannot rule one out."""
    if run.settings.get("quality_budget") != VERSION:
        return
    if (
        any(a.error in ("over_cap", "pi_over_cap") for a in run.attempts)
        and "limit" not in run.conflicts
    ):
        run.conflicts.append("limit")
    for a in run.attempts:
        if a.metrics.get("max_reply_reasoning_excess"):
            if "reasoning_count_excess" not in a.flags:
                a.flags.append("reasoning_count_excess")
            if "reasoning_count_excess" not in run.conflicts:
                run.conflicts.append("reasoning_count_excess")
    agent = "pi_request_limit" in run.settings
    old = previous(run.protocol.removesuffix("-v1"), agent)
    limits: dict[str, Value] = dict(old)
    if "thinking_budget_tokens" in run.settings:
        baseline = run.evidence.get("previous_reasoning_limit", run.evidence.get("thinking_budget"))
        limits["reasoning"] = (
            baseline if type(baseline) is int and 0 < baseline <= old["output"] else None
        )
    for name, threshold in limits.items():
        run.evidence[f"previous_{name}_limit"] = threshold
    keys = {
        "time": "exit_s" if agent else "elapsed_s",
        "requests": "bridge_requests",
        "output": "max_reply_output_tokens" if agent else "output_tokens",
        "reasoning": "max_reply_reasoning_tokens" if agent else "reasoning_tokens",
    }
    for a in run.attempts:
        if a.status not in ("pass", "fail", "error") or not a.metrics:
            continue
        flags = []
        for name, threshold in limits.items():
            key = keys[name]
            value = a.metrics.get(key)
            flag = None
            if type(threshold) is int and value is not None:
                if value > threshold:
                    flag = 1
                elif not a.metrics.get(key + "_incomplete"):
                    flag = 0
            flags.append(flag)
            a.metrics[f"previous_{name}_exceeded"] = flag
        a.metrics["previous_limits_exceeded"] = 1 if 1 in flags else None if None in flags else 0


def _label(value: Value):
    return f"{value:,}" if type(value) is int else "unknown"


def changes(run: Run) -> list[str]:
    """Explain only recorded differences. Never infer engine enforcement from a request."""
    notes = []
    observed = run.evidence
    s = run.settings
    if s.get("quality_budget") == VERSION:
        agent = "pi_request_limit" in s
        old = previous(run.protocol.removesuffix("-v1"), agent)
        if run.protocol == "repository-hard-v1" and s.get("concurrency") == 2:
            notes.append("Repository C2 · two independent workers measure concurrent throughput.")
        extra = f", 64 → {_label(s.get('pi_request_limit'))} requests per process" if agent else ""
        notes.append(
            f"Quality v1 · {old['time']} → {_label(s.get('timeout_s'))} seconds{extra}. "
            f"Total per reply {old['output']:,} → {_label(s.get('pi_output_limit' if agent else 'limit'))}. "
            "One allowance across hosts, suites and efforts after long investigations hit limits."
        )
        if "thinking_budget_tokens" in s:
            notes.append(
                f"Launch thinking allowance {_label(observed.get('thinking_budget'))}, "
                f"requested {_label(s['thinking_budget_tokens'])} within the reply total. "
                f"Previous comparison ceiling {_label(observed.get('previous_reasoning_limit'))}. "
                "Server enforcement unverified."
            )
        passed = [a for a in run.attempts if a.status == "pass"]
        within = sum(a.metrics.get("previous_limits_exceeded") == 0 for a in passed)
        over = sum(a.metrics.get("previous_limits_exceeded") == 1 for a in passed)
        on_time = sum(a.metrics.get("previous_time_exceeded") == 0 for a in passed)
        notes.append(
            f"Passed attempts · {len(passed)}/{len(run.attempts)}, {on_time} confirmed within {old['time']} s. "
            f"Previous limits · {within} within, {over} exceeded, {len(passed) - within - over} unknown. "
            "Observed usage only. Scores unchanged."
        )
        for a in run.attempts:
            reasons = [
                name
                for name in ("time", "requests", "output", "reasoning")
                if a.metrics.get(f"previous_{name}_exceeded") == 1
            ]
            if reasons:
                notes.append(f"{a.key} ({a.status}) exceeded previous {', '.join(reasons)}.")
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
