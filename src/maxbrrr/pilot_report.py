"""Descriptive A/A calibration for one frozen series. Never selects a reference."""

from pathlib import Path
from statistics import median

import typer

from . import assessment, history, repeats, replay, sidecar, tasks
from .domain import Run


def _cost(run: Run, passed: int):
    if (
        passed
        and run.duration_s
        and run.ended
        and not run.interrupted
        and all(a.status in ("pass", "fail") for a in run.attempts)
    ):
        return run.duration_s / passed
    return None


def _total(run: Run, key: str):
    counts = [a.metrics.get(key) for a in run.attempts]
    return sum(v for v in counts if v is not None) if None not in counts else None


def summarize(root: Path, runs: list[Run]) -> str:
    """The first two runs are controls. A second draw is not an independent workload."""
    from . import coding

    if len(runs) < 2 or len({r.id for r in runs}) != len(runs):
        raise ValueError("Supply unique run IDs including two unchanged controls.")
    base, repeat = runs[:2]
    if base.protocol != "screen-v1":
        raise ValueError("Use the sequential four-case screen.")
    if base.profile != repeat.profile or repeats.dimensions(base) != repeats.dimensions(repeat):
        raise ValueError("Control settings differ.")
    for a, b in zip(base.attempts, repeat.attempts, strict=True):
        left = a.outcomes.get("initial_request_hash")
        right = b.outcomes.get("initial_request_hash")
        if left and right and left != right:
            raise ValueError("Initial control requests differ.")
    expected = [(a.key, a.fixture) for a in tasks.select(root, "screen", None, 1)]
    for run in runs:
        if (
            run.settings.get("concurrency") != 1
            or run.settings.get("timing") != "pi-json-v1"
            or [(a.key, a.fixture) for a in run.attempts] != expected
        ):
            raise ValueError("Incomplete or changed sequential screen plan.")
        for a in run.attempts:
            dispatched = a.status in ("pass", "fail") or a.cap is not None or a.cache is not None
            if dispatched and (
                not a.cap or a.cap != run.settings.get("pi_output_limit") or a.cache != "fresh"
            ):
                raise ValueError("Changed screen budget or cache protocol.")
        repeats.validate([[base], [run]] if run is not base else [[base]])
        replay._options(root, run, replay.load(root, run))
        if run.evidence.get("input_digest") != base.evidence.get(
            "input_digest"
        ) or run.settings.get("seed") != base.settings.get("seed"):
            raise ValueError("Different inputs or requested seed.")
    lines = [
        "# Frozen screen · pilot-v1",
        "",
        "The first two rows repeat one control. The range describes these runs only. All rows reuse one input set. No promotion decision.",
        "",
        "| Run | Profile | Strict | Open | Probes | Wall s | s/pass | Out | Reason | Calls | First useful s (n) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    notes = []
    costs = []
    recoveries = []
    missing = 0
    valid = []
    for run in runs:
        passed = sum(a.status == "pass" for a in run.attempts)
        unresolved = sum(a.status not in ("pass", "fail") for a in run.attempts)
        times = [t for a in run.attempts if (t := a.metrics.get("first_useful_s")) is not None]
        issues = sidecar.issues(root, run)
        cost = _cost(run, passed)
        problems = coding._issues(run) + (issues or [])
        if problems:
            cost = None
            notes.append(f"{run.id} · " + ", ".join(problems) + ".")
        costs.append(cost)
        valid.append(cost is not None)
        probes = run.evidence.get("probe_passes")
        probe_cell = f"{probes}/6" if probes is not None else "—"
        if probes != 6:
            notes.append(
                f"{run.id} · probes · {run.evidence.get('probe_results') or 'coverage unknown'}"
            )
        for job in assessment.project(run, root=root, archive=root):
            behavior = any(
                req.name == "functional" and req.result == "pass" for req in job.requirements
            )
            for req in job.requirements:
                if behavior and req.name == "regression_test" and req.result == "fail":
                    notes.append(
                        f"{run.id} · {job.attempt} · behavior passed, regression test failed ({req.reason or 'unknown reason'})."
                    )
                if req.name in ("bare_finding_v1", "line_only_recovery") and req.result == "pass":
                    recoveries.append(f"- {run.id} · {job.attempt} · {req.name}")
                if req.name == "answer_replay" and req.result == "unknown":
                    notes.append(
                        f"{run.id} · {job.attempt} · private replay unavailable ({req.reason})."
                    )
        if issues is None:
            missing += 1
        if unresolved:
            notes.append(f"{run.id} · unresolved jobs exclude cost comparisons.")
        reason = _total(run, "reasoning_tokens")
        out = _total(run, "output_tokens")
        calls = _total(run, "tool_calls")
        lines.append(
            f"| {run.id} | {run.profile} | {passed}/{len(run.attempts)} | {unresolved} | {probe_cell} | {history.fmt(run.duration_s)} | {history.fmt(cost)} | {history.fmt(out)} | {history.fmt(reason)} | {history.fmt(calls)} | {history.fmt(median(times) if times else None)} ({len(times)}) |"
        )
    lines += [
        "",
        "Open includes errors, pending reviews and unfinished cases. Probes include prerequisite skips as non-passes and run outside the timer. Costs include failed attempts and grading. First useful action is the median time to the start of a successful tool call.",
        "",
    ]
    if costs[0] and costs[1]:
        low, high = sorted((costs[0], costs[1]))
        lines.append(
            f"Control cost range {low:.2f}–{high:.2f} s/pass. Spread relative to the faster control {high / low - 1:.1%}."
        )
    lines += [
        "",
        "## Cases",
        "",
        "| Case | " + " | ".join(f"{i}. {r.profile}" for i, r in enumerate(runs, 1)) + " |",
        "|---|" + "---|" * len(runs),
    ]
    disagreements = []
    for group in zip(*(r.attempts for r in runs), strict=True):
        p, q = group[:2]
        if p.status != q.status or p.error != q.error or p.checks != q.checks:
            disagreements.append(p.case)
        cells = []
        for a in group:
            outcome = a.error or a.status
            reason = a.outcomes.get("go_regression_v2") or a.outcomes.get("go_regression_v1")
            if a.checks.get("regression_test") is False and reason:
                outcome += " / " + reason
            secs = history.fmt(a.metrics.get("validated_s"))
            cells.append(f"{outcome} · {secs} s")
        lines.append(f"| {p.case} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Control outcome or requirement disagreements · "
        + (", ".join(disagreements) or "none")
        + ".",
        "",
    ]
    for idx, run in enumerate(runs[1:], 1):
        matches = changed = unknown = 0
        ratios = []
        shared = 0
        for old, new in zip(base.attempts, run.attempts, strict=True):
            left = old.outcomes.get("initial_request_hash")
            right = new.outcomes.get("initial_request_hash")
            if not left or not right:
                unknown += 1
            elif left == right:
                matches += 1
            else:
                changed += 1
            a, b = old.metrics.get("validated_s"), new.metrics.get("validated_s")
            if old.status == new.status == "pass":
                shared += 1
                if valid[0] and valid[idx] and a and b:
                    ratios.append(b / a)
        delta = f"{median(ratios) - 1:+.1%}" if ratios else "unknown"
        lines.append(
            f"- {run.id} vs first control · initial requests {matches} equal, {changed} different, {unknown} unknown. Median paired time change {delta} on {len(ratios)}/{shared} shared passes."
        )
    if recoveries:
        lines += [
            "",
            "## Diagnostic recoveries",
            "",
            "Original strict scores are unchanged.",
            "",
            *recoveries,
        ]
    if missing:
        notes.append(f"No request-bound service sidecar for {missing}/{len(runs)} runs.")
    lines += [
        "",
        "A different model or effort can change the first request. Check cache state, per-task losses and incidents before attributing a difference to one setting.",
        "",
        *notes,
    ]
    return "\n".join(lines)


def command(ctx: typer.Context, ids: list[str]):
    """Compare two unchanged screen controls followed by any replays of the same bundle."""
    try:
        typer.echo(summarize(ctx.obj, [history.read(ctx.obj, key) for key in ids]))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
