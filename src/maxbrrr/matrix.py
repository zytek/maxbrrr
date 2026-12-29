"""Offline deployment comparisons over explicitly selected, immutable run records."""

import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import median

import typer
from markdown_it import MarkdownIt

from . import coding, deployment, efficiency, history, paired, parallel
from .domain import Run, safe_alias

_NO_PREFLIGHT = {"parallel-speed-v1", "foreground-v1", "stability-v1", "agent-probe-v1"}


def _label(value):
    return safe_alias(value) if isinstance(value, str) and value else None


def _rate(run: Run, name: str):
    values = [a.metrics.get(name) for a in run.attempts]
    n = values.count(1) + values.count(0)
    if n:
        unknown = len(values) - n
        return f"{values.count(1)}/{n}" + (f" (+{unknown} unknown)" if unknown else "")


def _median(run: Run, key: str):
    values = [
        v
        for a in run.attempts
        if (not key.startswith("phase_") or a.metrics.get("phase_version") == 1)
        and (v := a.metrics.get(key)) is not None
        and v >= 0
    ]
    if values:
        return f"{history.fmt(median(values))} ({len(values)})"


def _engine_rate(run: Run, phase: str):
    """NInfer exposes both the actual token counter and execution timer."""
    m = run.machine
    count = m.get(
        "engine_computed_prefill_tokens" if phase == "prefill" else "engine_decode_tokens"
    )
    seconds = m.get(f"engine_execution_{phase}_s")
    if (
        run.engine == "ninfer"
        and m.get("engine_status") == "ok"
        and not m.get("engine_ambiguous_series")
        and not _incidents(run)
        and type(count) is int
        and count >= 0
        and isinstance(seconds, (int, float))
        and not isinstance(seconds, bool)
        and seconds > 0
    ):
        return count / seconds


def _incidents(run: Run):
    return history.incidents(run) + [
        key
        for key in ("engine_counter_reset", "engine_unreachable", "service_counter_reset")
        if run.machine.get(key)
    ]


@dataclass
class Row:
    index: int
    run: Run
    deployment: dict

    @property
    def passed(self):
        n = sum(a.status == "pass" for a in self.run.attempts)
        return int(n == len(self.run.attempts) == 4) if self.run.protocol == "journey-v1" else n

    @property
    def planned(self):
        return 1 if self.run.protocol == "journey-v1" else len(self.run.attempts)

    @property
    def wall(self):
        value = self.run.duration_s
        return value if value is not None and value >= 0 else None

    @property
    def unresolved(self):
        return sum(a.status not in ("pass", "fail") for a in self.run.attempts)

    @property
    def complete(self):
        r = self.run
        return bool(
            r.ended
            and not r.interrupted
            and not self.unresolved
            and r.duration_s
            and r.duration_s > 0
        )

    def cost(self, value):
        if self.complete and self.passed and value is not None:
            return value / self.passed

    def issues(self):
        r = self.run
        issues = _incidents(r)
        if self.deployment.get("status") == "incident":
            issues.append("deployment incident")
        if deployment.contradictions(self.deployment["issues"]):
            issues.append("contradictory deployment evidence")
        if parallel.is_queue(r) and not self.deployment.get("verified_concurrency"):
            issues.append("unverified client overlap")
        if not self.complete or not r.attempts or (r.warmup and r.warmup.status != "pass"):
            issues.append("incomplete or unresolved")
        if not self.passed:
            issues.append("no verified passes")
        if r.evaluator in ("", "unknown") or r.evaluator.endswith("-dirty"):
            issues.append("unverified evaluator")
        if any(not a.fixture for a in r.attempts):
            issues.append("missing fixture")
        if r.conflicts:
            issues.append("profile conflicts")
        if r.settings.get("purpose") == "validation":
            issues.append("validation only")
        if not re.fullmatch("[a-f0-9]{64}", str(r.evidence.get("input_digest"))):
            issues.append("missing frozen inputs")
        if r.settings.get("timing") == "pi-json-v1":
            issues.extend(coding._issues(r))
        elif not r.evidence.get("launch_id") or not re.fullmatch(
            "[a-f0-9]{64}", str(r.evidence.get("review_digest"))
        ):
            issues.append("unverified review or launch")
        if r.protocol == history.VERSION:
            if history.eligibility(r):
                issues.append("ineligible raw speed")
        elif r.protocol not in _NO_PREFLIGHT and r.evidence.get("preflight") != "verified":
            issues.append("unverified preflight")
        if any(a.error == "session_leak" or a.metrics.get("review_pending") for a in r.attempts):
            issues.append("session leak or review pending")
        return list(dict.fromkeys(issues))


def _overlap(x: Run, y: Run):
    try:
        return bool(paired.overlap(x, y))
    except (ValueError, OverflowError, OSError):
        return False


def _mismatch(x: Run, y: Run):
    pairs = history.matched(x, y)
    if len(pairs) != len(x.attempts) or len(pairs) != len(y.attempts):
        yield f"protocol, settings or plan differ ({len(pairs)} matches)"
    if x.evidence.get("input_digest") != y.evidence.get("input_digest"):
        yield "different frozen inputs"
    if x.evaluator != y.evaluator:
        yield "different evaluator"
    for key in (
        "snapshot",
        "runner",
        "seed",
        "harness",
        "harness_digest",
        "tools",
        "pi_version",
        "pi_output_limit",
        "limit",
    ):
        if x.settings.get(key) != y.settings.get(key):
            yield f"different {key}"
    if x.settings.get("shared_runner") or y.settings.get("shared_runner"):
        if x.settings.get("shared_runner") != y.settings.get("shared_runner"):
            yield "paired and solo"
        elif (
            x.settings.get("shared_runner") != "lima-pair-v1"
            or not x.change
            or x.change != y.change
            or not _overlap(x, y)
        ):
            yield "unconfirmed shared run"
    if (
        x.protocol == y.protocol
        and (parallel.is_queue(x) or parallel.is_queue(y))
        and any("concurrency" not in r.settings for r in (x, y))
    ):
        yield "missing queue width"
        return
    yield from sorted(
        {s for reasons in history.timing_exclusions(x, y, pairs).values() for s in reasons}
    )


def _frontier(rows: list[Row], *, memory: bool):
    def objectives(row):
        return (-row.passed, row.run.duration_s, row.deployment["peak_mib"] if memory else 0)

    costs = {r.index: objectives(r) for r in rows}
    return ", ".join(
        f"#{i}"
        for i, point in costs.items()
        if not any(
            other != point and all(a <= b for a, b in zip(other, point, strict=True))
            for other in costs.values()
        )
    )


def _tradeoffs(rows: list[Row]):
    reasons = {r.index: r.issues() for r in rows}
    for left, right in combinations(rows, 2):
        reasons[right.index].extend(
            f"{issue} vs #{left.index}" for issue in _mismatch(left.run, right.run)
        )
    if any(reasons.values()):
        yield "**Descriptive only.** Pareto comparison withheld for this selection."
        yield ""
        for i, issues in reasons.items():
            if issues:
                yield f"- #{i} · {', '.join(issues)}"
        return
    yield "**Pareto frontier** · More verified passes and lower campaign wall time · " + _frontier(
        rows, memory=False
    )
    yield ""
    if {r.deployment.get("memory_source") for r in rows} in ({"operator"}, {"local"}) and all(
        r.deployment.get("peak_mib") is not None and r.deployment["status"] == "observed"
        for r in rows
    ):
        yield "Adding lower serving-host peak memory · " + _frontier(rows, memory=True)
    else:
        yield "Memory frontier unavailable without comparable serving-host peak evidence."
    yield ""
    yield "A row remains on the frontier if no other row is at least as good on every listed objective and better on one. Ties remain. Single observations cannot establish a winner or isolate causes."


def _table(headers: str, rows):
    yield "| # | " + headers + " |"
    yield "|---|" + "---|" * (headers.count("|") + 1)
    for index, row in enumerate(rows, 1):
        yield f"| {index} | " + " | ".join(map(history.fmt, row)) + " |"
    yield ""


def _configuration(row: Row):
    r, d = row.run, row.deployment
    target = r.settings.get("target") or r.machine.get("server_system_product")
    return (
        _label(r.id),
        _label(target),
        _label(r.engine),
        _label(r.model),
        _label(d.get("quantization")),
        _label(d.get("backend")),
        _label(r.profile),
        _label(r.settings.get("reasoning")),
        _label(r.protocol),
        "paired" if r.settings.get("shared_runner") else "solo",
    )


def _scores(row: Row, energy: bool):
    run, deployment = row.run, row.deployment
    tokens = efficiency.total(run.attempts, "output_tokens")
    return (
        f"{row.passed}/{row.planned}",
        row.unresolved,
        _rate(run, "functional_pass"),
        _rate(run, "test_quality"),
        row.wall,
        tokens,
        efficiency.total(run.attempts, "reasoning_tokens"),
        row.cost(run.duration_s),
        row.cost(tokens),
        row.cost(deployment.get("energy_j")) if energy else None,
        _label(deployment.get("energy_scope")),
    )


def _timings(run: Run):
    visible = "first_visible_s" if run.settings.get("timing") == "pi-json-v1" else "visible_s"
    for key in (
        "first_useful_s",
        visible,
        "elapsed_s",
        "validation_s",
        "phase_wait_s",
        "phase_reasoning_s",
        "phase_answer_s",
        "phase_recovery_s",
    ):
        yield _median(run, key)


def _resources(d: dict):
    for key in (
        "model_mib",
        "load_s",
        "warmup_s",
        "peak_mib",
        "headroom_mib",
        "service_peak_mib",
        "verified_context",
        "verified_concurrency",
    ):
        yield d.get(key)
    yield _label(d.get("memory_source"))
    yield _label(d["status"])
    yield ", ".join(safe_alias(issue) for issue in d["issues"]) or "none"


def _report(rows: list[Row]):
    yield "# Configuration matrix"
    yield ""
    yield "matrix-v1 · Each row is one run. A dash means unavailable. No baseline is selected."
    yield ""
    yield from _table(
        "Run | Target | Engine | Model | Quantization | Backend | Profile | Effort | Protocol | Runner",
        map(_configuration, rows),
    )
    for row in rows:
        yield from history.recipe_changes(row.run, f" · #{row.index}")
    yield from _tradeoffs(rows)
    yield ""
    yield "## Correctness and cost"
    yield ""
    scopes = {row.deployment.get("energy_scope") for row in rows} - {None}
    energy = scopes in ({"system"}, {"accelerator"}) and all(
        row.deployment["status"] != "incident"
        and not _incidents(row.run)
        and not deployment.contradictions(row.deployment["issues"])
        for row in rows
    )
    yield from _table(
        "Pass / plan | Unresolved | Implementation | Test quality | Wall s | Output | Reasoning | s/pass | Output/pass | J/pass | Energy scope",
        (_scores(row, energy) for row in rows),
    )
    yield "Pass counts use the entire plan. Implementation and test quality use observed verdicts. Costs include failures. Per-pass costs require a completed campaign with at least one pass. Wall is the recorded campaign duration. Output excludes warmup and includes reported reasoning. Energy covers run creation to completion."
    if scopes and not energy:
        yield "Energy costs withheld due to inconsistent evidence or incidents."
    if any(row.run.protocol == "journey-v1" for row in rows):
        yield "A journey counts as one pass only when all four stages pass."
    yield ""
    yield "## Timing"
    yield ""
    yield from _table(
        "Useful tool s | Visible s | Task s | Validation s | Wait s | Reasoning s | Answer s | Recovery s | Warmup request s",
        (
            (
                *_timings(row.run),
                row.run.warmup.metrics.get("elapsed_s") if row.run.warmup else None,
            )
            for row in rows
        ),
    )
    yield "Medians with observed counts, including failures. Useful tool measures time to the start of the first successful tool. Wait is summed request delay to first payload. Reasoning and answer measure observed streaming spans. Recovery follows the first failed test. Intervals can overlap."
    yield ""
    yield from _table(
        "Engine prefill tok/s | Engine decode tok/s | Client decode tok/s | Server tok/s | Request tok/s | Agent tok/s",
        (
            (
                _engine_rate(row.run, "prefill"),
                _engine_rate(row.run, "decode"),
                *(
                    _median(row.run, key)
                    for key in ("decode_tps", "server_tps", "e2e_tps", "agent_tps")
                ),
            )
            for row in rows
        ),
    )
    yield "Engine rates use NInfer token and execution counters for the whole telemetry window, potentially including warmup and other clients. Client, server-reported, request and agent medians have different boundaries. Tokenizers can differ."
    yield ""
    yield "## Deployment"
    yield ""
    yield from _table(
        "Model MiB | Load s | Warmup s | Host peak MiB | Headroom MiB | Service peak MiB | Context | Concurrency | Memory source | Status | Issues",
        (_resources(row.deployment) for row in rows),
    )
    yield "Context is the largest successful on-target input observed in a context curve. Concurrency measures overlapping client requests. Review deployment evidence and any issues before choosing a configuration."
    yield ""


def _html(rows: list[Row], report: str):
    style = Path(__file__).with_name("viewer.css").read_text()
    md = (
        MarkdownIt("commonmark", {"html": False})
        .enable("table")
        .disable(["link", "image", "autolink"])
    )
    charts = []
    for label, values, ceiling in (
        (
            "Pass / plan",
            [n.passed / n.planned if n.planned else None for n in rows],
            1,
        ),
        ("Campaign wall · s", [n.wall for n in rows], None),
        ("Seconds per pass", [n.cost(n.wall) for n in rows], None),
        ("Serving-host peak · MiB", [n.deployment.get("peak_mib") for n in rows], None),
    ):
        if all(v is None for v in values):
            continue
        high = ceiling or max(v for v in values if v is not None) or 1
        charts.append(f'<section class="card"><strong>{label}</strong>')
        for n, value in zip(rows, values, strict=True):
            text = f"{value:.1%}" if ceiling and value is not None else history.fmt(value)
            bar = f'<i style="width:{value / high * 100:.3f}%"></i>' if value is not None else ""
            charts.append(
                f'<div class="row"><b>#{n.index}</b><span>{bar}</span><code>{text}</code></div>'
            )
        charts.append("</section>")
    intro, heading, body = report.partition("## Correctness and cost")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Configuration matrix · maxbrrr</title><style>{style}
.cards{{grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr))}}
.card{{--color:var(--blue)}}
.card:first-child{{--color:#18846c}}
.row{{grid-template-columns:2em 1fr 4.5em}}
.row code{{text-align:right}}
.card strong{{font-size:18px}}
</style></head><body><main><header><b>maxbrrr</b>Offline comparison</header>
<article>{md.render(intro)}</article><div class="cards">{"".join(charts)}</div>
<article>{md.render(heading + body)}</article>
</main></body></html>"""


def command(
    ctx: typer.Context, ids: list[str], html: Path | None = None, markdown: Path | None = None
):
    """Compare two or more saved RUN IDs offline. Print Markdown unless writing files."""
    if len(ids) < 2 or len(set(ids)) != len(ids):
        raise typer.BadParameter("Select at least two distinct runs without duplicates.")
    for path, suffix in ((html, ".html"), (markdown, ".md")):
        if path and (path.suffix.lower() != suffix or path.exists()):
            raise typer.BadParameter(f"Use a new {suffix} file.")
    try:
        runs = [history.read(ctx.obj, key) for key in ids]
        rows = [Row(i, r, deployment.summary(ctx.obj, r)) for i, r in enumerate(runs, 1)]
        report = "\n".join(_report(rows))
        if html:
            history.atomic(html, _html(rows, report), create=True)
            typer.echo(str(html))
        if markdown:
            history.atomic(markdown, report, create=True)
            typer.echo(str(markdown))
    except (ValueError, OSError):
        raise typer.BadParameter(
            "Check saved runs, deployment evidence and output files."
        ) from None
    if not html and not markdown:
        typer.echo(report, nl=False)
