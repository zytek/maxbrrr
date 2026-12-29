"""Client-only repeat schedules and descriptive reports over explicit run IDs."""

from collections import Counter, defaultdict
from statistics import median
from typing import Literal

import typer

from . import history, quality, reliability, single, tasks, workloads
from .domain import WIDTH_LIMITS, Attempt, Run

app = typer.Typer(no_args_is_help=True)
MAX_SEED = 2**31 - 1
SUITES = (
    *tasks.SUITES,
    "task",
    "parallel-agent",
    "mixed-agent",
    *WIDTH_LIMITS,
    "tool-decisions",
    "agent-probe",
    "sessions",
    "journey",
    *single.SUITES,
)


@app.command()
def plan(
    mode: Literal["quick", "routine", "targeted"] = typer.Argument("routine"),
    seeded: Literal["none", "a", "b", "both"] = "none",
    first_seed: int = typer.Option(101, min=0, max=MAX_SEED),
    count: int | None = typer.Option(None, min=1, max=1000),
):
    """Print run flags in execution order. Each new launch label requires an external restart."""
    minimum = {"quick": 1, "routine": 5, "targeted": 10}[mode]
    n = count or minimum
    if n < minimum or (mode == "quick" and n != 1) or first_seed + n - 1 > MAX_SEED:
        raise typer.BadParameter("Check mode count and seed range (0 to 2147483647).")
    typer.echo("repeat\tside\tlaunch\trun flags")
    for i, side, launch in schedule(n):
        option = (
            f"--seed {first_seed + i - 1}" if seeded in ("both", side.lower()) else "--unseeded"
        )
        typer.echo(f"{i}\t{side}\t{launch}\t--change {launch} {option}")


def schedule(n: int):
    launches = Counter()
    previous = None
    for i in range(n):
        for side in "BA" if i % 2 else "AB":
            if previous != side:
                launches[side] += 1
            previous = side
            launch = f"{side}{launches[side]}"
            yield i + 1, side, launch


def dimensions(r: Run):
    data = history.dimensions(r)
    for k in (
        "seed",
        "seed_override",
        "observed.operator_captured_at",
        "observed.operator_source",
        "observed.client_peak",
        "observed.input_digest",
        "observed.launch_id",
        "observed.probe_passes",
        "observed.probe_results",
        "observed.probe_misses_v1",
    ):
        data.pop(k, None)
    return data


def validate(groups: list[list[Run]]):
    if len(groups) not in (1, 2) or not all(groups):
        raise ValueError("Supply one or two groups of runs.")
    runs = [r for g in groups for r in g]
    if len({r.id for r in runs}) != len(runs):
        raise ValueError("Supply unique run IDs.")
    base = runs[0]
    if base.protocol not in {s + "-v1" for s in SUITES} or not base.attempts:
        raise ValueError("Use original Pi, agent-probe or standalone runs.")
    # An interrupted task may lack request fields that are only filled at dispatch.
    for r in runs:
        if r.settings.get("purpose") == "validation":
            raise ValueError("Keep validation runs outside scored repeats.")
        if r.protocol != base.protocol or any(
            r.settings.get(k) != base.settings.get(k)
            for k in (
                "concurrency",
                "timeout_s",
                "timing",
                "usage",
                "bridge",
                "pi_version",
                "shared_runner",
                "tools",
                "grader",
                "limit",
                "padding_k",
                "compact_at",
                "pi_output_limit",
                "quality_budget",
                "thinking_budget_tokens",
                "pi_request_limit",
                "budget_s",
                "sizes_tokens",
            )
        ):
            raise ValueError("Workload, harness, concurrency or budget differs.")
        keys = [a.key for a in r.attempts]
        if len(set(keys)) != len(keys) or keys != [a.key for a in base.attempts]:
            raise ValueError("Different or duplicate planned attempts.")
        if "seed" in r.settings and type(r.settings["seed"]) is not int:
            raise ValueError("Invalid seed evidence.")
    for column in zip(*(r.attempts for r in runs), strict=True):
        if any(not a.fixture and a.status in ("pass", "fail") for a in column):
            raise ValueError("Missing scored fixture.")
        for field in ("fixture", "cap", "target", "cache"):
            values = {
                getattr(a, field)
                for a in column
                if a.status in ("pass", "fail") or getattr(a, field) not in (None, "")
            }
            if len(values) > 1:
                raise ValueError("Fixture, cache protocol or attempt budget differs.")
    for group in groups:
        first = group[0]
        scope = dimensions(first)
        if any(
            r.profile != first.profile
            or dimensions(r) != scope
            or ("seed" in r.settings) != ("seed" in first.settings)
            for r in group[1:]
        ):
            raise ValueError(
                "Configuration changed within a group. Separate configurations and seed modes."
            )


def spread(values):
    if not values:
        return "—"
    return f"{median(values):.2f} [{min(values):.2f}–{max(values):.2f}]"


def _decision_reason(a: Attempt) -> str:
    """Explain failed checks without inferring actual side effects."""
    c = a.checks
    if a.status != "fail" or a.error != "invalid_response":
        return "other or missing evidence"
    if c.get("no_action") is False:
        return "unexpected call proposed"
    if c.get("complete") is False:
        return "incomplete response"
    if c.get("complete") is not True:
        return "other or missing evidence"
    if c.get("no_action") is True and c.get("answer") is False:
        return "answer mismatch with no call"
    if c.get("single_call") is False:
        return "call count"
    if c.get("single_call") is True:
        if c.get("tool") is False:
            return "tool name, type or ID"
        if c.get("tool") is True and c.get("arguments") is False:
            return "UTF-8 byte mismatch" if c.get("utf8_bytes") is False else "arguments"
    return "other or missing evidence"


def _diagnostics(runs: list[Run]) -> list[str]:
    out = []
    if runs[0].protocol == "tool-decisions-v1":
        counts = Counter(
            _decision_reason(a) for r in runs for a in r.attempts if a.status == "fail"
        )
        out.extend(["", "Tool decisions v1 · proposed actions only. No tool was executed."])
        out.extend(f"- {reason} · {count}" for reason, count in sorted(counts.items()))
    if any("probe_results" in r.evidence or "preflight" in r.evidence for r in runs):
        covered = passed = sent = 0
        for r in runs:
            try:
                probes = workloads.sent_probes(r)
            except ValueError:
                continue
            covered += 1
            sent += len(probes)
            passed += int(str(r.evidence["probe_passes"]))
        out.extend(["", f"Preflight v1 · {covered}/{len(runs)} records verified outside timing."])
        if covered:
            skipped = covered * len(workloads.probe_plan()) - sent
            out.append(
                f"Passed {passed}/{sent} sent · invalid replies {sent - passed} · "
                f"dependent skips {skipped}."
            )
    return out


def summarize(side: str, runs: list[Run], expected: int) -> list[str]:
    first = runs[0]
    out = [
        f"## {side} · {first.profile} · {first.model}",
        "",
        "| Run | Change | Requested seed | Pass / planned | Wall s | Warnings |",
        "|---|---|---:|---:|---:|---|",
    ]
    times = []
    cases: dict[str, list[Attempt]] = defaultdict(list)
    clean = len(runs) == expected
    for r in runs:
        warnings = history.incidents(r) + r.conflicts
        if r.warmup and r.warmup.status != "pass":
            warnings.append("warmup failed")
        if (
            r.interrupted
            or not r.ended
            or any(a.status not in ("pass", "fail") for a in r.attempts)
        ):
            warnings.append("incomplete")
        if r.evidence.get("input_digest") and not r.evidence.get("launch_id"):
            warnings.append("exploratory · no reviewed launch")
        if r.duration_s is None or r.duration_s <= 0:
            warnings.append("missing time")
        else:
            times.append(r.duration_s)
        if warnings:
            clean = False
        for a in r.attempts:
            cases[a.case].append(a)
        passed = sum(a.status == "pass" for a in r.attempts)
        out.append(
            f"| {r.id} | {r.change or '—'} | {r.settings.get('seed', 'omitted')} "
            f"| {passed}/{len(r.attempts)} | {history.fmt(r.duration_s)} "
            f"| {', '.join(warnings) or '—'} |"
        )
    items = [a for r in runs for a in r.attempts]
    counts = Counter(a.status for a in items)
    missing = expected - len(runs)
    total = expected * len(first.attempts)
    unresolved = total - counts["pass"] - counts["fail"]
    skipped = sum(a.error == "missing_prerequisite" for a in items)
    journey = first.protocol == "journey-v1"
    passed = (
        sum(all(a.status == "pass" for a in r.attempts) for r in runs)
        if journey
        else counts["pass"]
    )
    cost = sum(times) / passed if clean and passed else None
    unit = "all-stage success" if journey else "pass"
    if journey:
        snapshots = sum(r.attempts[-1].outcomes.get("snapshot") == "pass" for r in runs)
        handoffs = sum(r.attempts[-1].status == "pass" for r in runs)
        out.extend(
            [
                "",
                (
                    f"All stages passed {passed}/{expected} · Final code passed {snapshots}/{expected} "
                    f"· Final stage including handoff passed {handoffs}/{expected}."
                ),
                "The attempts below are cumulative stages of one job per run.",
            ]
        )
    out.extend(
        [
            "",
            (
                f"Passed {quality.ratio(counts['pass'], total)} planned attempts. "
                f"Failed {counts['fail']}. Unresolved {unresolved}."
            ),
            (
                f"Blocked by prerequisite {skipped} · Missing runs {missing} "
                f"· Missing attempts from those runs {missing * len(first.attempts)}."
            ),
            (
                f"Run wall s median [range] {spread(times) if clean else '—'}. "
                f"Total wall s per {unit} {history.fmt(cost)}."
            ),
        ]
    )
    if not clean:
        out.append("Incomplete or conflicting evidence. Suite timing aggregates withheld.")
    seeds = [r.settings.get("seed") for r in runs]
    if seeds[0] is not None and len(set(seeds)) < len(seeds):
        out.append("Repeated seed requests. These repeats do not span distinct seeds.")
    if any(a.error == "session_leak" for a in items):
        out.append("Isolation failure. Block promotion.")
    out.extend(
        [
            "",
            "| Case | Pass / planned | Unresolved | First useful tool s · median [range] (n) | Slowest elapsed s |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for case, attempts in cases.items():
        n = len(attempts) // len(runs) * expected
        passed = sum(a.status == "pass" for a in attempts)
        unresolved = n - sum(a.status in ("pass", "fail") for a in attempts)
        latency = [t for a in attempts if (t := a.metrics.get("first_useful_s")) is not None]
        slow = max(
            (t for a in attempts if (t := a.metrics.get("elapsed_s")) is not None), default=None
        )
        out.append(
            f"| {case} | {passed}/{n} | {unresolved} | {spread(latency)} ({len(latency)}) | {history.fmt(slow)} |"
        )
    out.extend(_diagnostics(runs))
    out.extend(reliability.diagnostics(runs))
    return out


def render(groups: list[list[Run]], expected: int | None = None, target_pp: float = 5) -> str:
    validate(groups)
    n = expected if expected is not None else max(map(len, groups))
    if any(len(group) > n for group in groups):
        raise ValueError("More runs supplied than expected.")
    out = [
        f"# Repeats · {groups[0][0].protocol} · {n} planned per side",
        "",
        "Descriptive only. Seed effectiveness and launch boundaries are unverified. Missing values use —. Per-case times include failures where observed.",
    ]
    if len(groups) == 2:
        a, b = groups
        inputs = [[r.evidence.get("input_digest") for r in group] for group in groups]
        if inputs[0] == inputs[1] and len(a) == n and all(inputs[0]):
            out.append("Frozen inputs match by repeat position.")
            if len(set(inputs[0])) != n:
                out.append("Input bundles were reused across repeats.")
        else:
            out.append("Frozen input pairing is incomplete or unverified.")
        seeds = [[r.settings.get("seed") for r in group] for group in groups]
        if (
            seeds[0] == seeds[1]
            and len(a) == n
            and None not in seeds[0]
            and len(set(seeds[0])) == n
        ):
            out.append("Distinct requested seeds match by repeat position.")
        else:
            out.append("No complete pairing by distinct requested seed. Compare descriptively.")
        x, y = dimensions(a[0]), dimensions(b[0])
        changes = [k for k in sorted(x.keys() | y.keys()) if x.get(k) != y.get(k)]
        out.append("Changed dimensions · " + (", ".join(changes) or "none recorded"))
        out.extend(reliability.paired(a, b, n))
    for side, group in zip("AB", groups, strict=False):
        out.extend(
            ["", *summarize(side, group, n), *reliability.retry_summary(group, n, target_pp)]
        )
    return "\n".join(out)


@app.command()
def report(
    ctx: typer.Context,
    ids: list[str],
    against: list[str] | None = typer.Option(None),
    expected: int | None = typer.Option(None, min=1),
    target_pp: float = typer.Option(5, min=0.01, max=100),
):
    """Summarize saved IDs in repeat order. Add one --against ID per run on side B."""
    try:
        groups = [
            [history.read(ctx.obj, key) for key in group] for group in (ids, against) if group
        ]
    except (ValueError, OSError):
        raise typer.BadParameter("Invalid or missing run record.") from None
    try:
        typer.echo(render(groups, expected, target_pp))
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
