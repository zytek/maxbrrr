"""Static offline views of reviewed run records. No trace, endpoint or browser scripts."""

from html import escape
from pathlib import Path
from typing import Annotated

import typer
from markdown_it import MarkdownIt

from . import history, quality
from .domain import Attempt, Run

_STYLE = Path(__file__).with_name("viewer.css")
_LIMIT = 80
_TABLE_LIMIT = 500_000


def _card(run: Run, side: str):
    rows = run.attempts
    passed = sum(a.status == "pass" for a in rows)
    failed = sum(a.status == "fail" for a in rows)
    warnings = history.incidents(run) + run.conflicts
    if run.interrupted:
        warnings.append("Interrupted")
    if run.settings.get("purpose") == "validation":
        warnings.append("Validation only")
    if run.protocol.startswith("legacy-"):
        warnings.append("Historical import")
    if any(
        "cache_unknown" in a.flags or (a.cache and a.metrics.get("cached_tokens") is None)
        for a in rows
    ):
        warnings.append("Cache unverified")
    bar = "".join(
        f'<i class="{kind}" style="width:{n / max(len(rows), 1):.4%}"></i>'
        for kind, n in (("pass", passed), ("fail", failed))
    )
    duration = f" · {history.fmt(run.duration_s)} s campaign" if run.duration_s is not None else ""
    return f"""<section class="card {side}"><div class="key"><b>{side}</b> {escape(run.profile)}</div>
    <p>{escape(run.engine)} · {escape(run.model)} · C{escape(history.fmt(run.settings.get("concurrency")))}</p>
    <strong>{passed} / {len(rows)}</strong> passed
    <div class="score">{bar}</div>
    <p>{failed} failed · {len(rows) - passed - failed} unresolved{duration}</p>
    <code>{escape(run.id)}</code><div class="warnings">{escape(" · ".join(warnings))}</div></section>"""


def _bars(rows: list[tuple[Attempt, ...]], key: str):
    data = [(group[0].key, [a.metrics.get(key) for a in group]) for group in rows]
    complete = [
        (label, values) for label, values in data if all(v is not None and v >= 0 for v in values)
    ]
    if not complete:
        return ""
    top = max((v or 0) for _, values in complete for v in values) or 1
    out = [
        f"<p>Available for {len(complete)} of {len(rows)} chart rows · scale 0 to {history.fmt(top)}</p>"
    ]
    for label, values in complete:
        bars = "".join(
            f'<div class="track {side}"><b>{side}</b><span><i style="width:{(v or 0) / top:.4%}"></i></span><code>{history.fmt(v)}</code></div>'
            for side, v in zip("AB", values, strict=False)
        )
        out.append(f'<div class="row"><code>{escape(label)}</code><div>{bars}</div></div>')
    return "".join(out)


def _charts(x: Run, y: Run | None):
    rows: list[tuple[Attempt, ...]]
    out = ["<h2>Case measurements</h2>"]
    if y:
        pairs = history.matched(x, y)
        excluded = history.timing_exclusions(x, y, pairs)
        rows = [(a, b) for a, b in pairs if a.status == b.status == "pass" and not excluded[a.key]]
        out.append(
            f"<p>{len(pairs)} matched · {len(rows)} comparable successes · {len(x.attempts) - len(pairs)} unmatched in A · {len(y.attempts) - len(pairs)} unmatched in B</p>"
        )
        if change := quality.wall_change([(a, b) for a, b in pairs if not excluded[a.key]]):
            out.append(f"<p>{escape(change)}</p>")
        for label, source, target, kind in (
            ("Lost", "pass", "fail", "loss"),
            ("Gained", "fail", "pass", "gain"),
        ):
            cases = [a.key for a, b in pairs if a.status == source and b.status == target]
            if cases:
                out.append(
                    f'<p class="{kind}"><b>{label} {len(cases)}</b> · {escape(", ".join(cases))}</p>'
                )
    else:
        rows = [(a,) for a in x.attempts if a.status == "pass"]
        out.append(
            f"<p>{len(rows)} successful observations. Review eligibility and warnings before comparing.</p>"
        )
    if len(rows) > _LIMIT:
        out.append(f"<p>Charts show the first {_LIMIT} eligible rows. Full results below.</p>")
        rows = rows[:_LIMIT]
    metrics = [("elapsed_s", "Wall time · s"), ("output_tokens", "Output tokens")]
    if x.settings.get("timing") == "pi-json-v1":
        metrics += [
            ("agent_tps", "Agent tok/s"),
            ("validated_s", "With checks · s"),
            ("first_tool_call_s", "First call · s"),
            ("compaction_s", "Compaction · s"),
        ]
    else:
        metrics += [
            ("e2e_tps", "End-to-end tok/s"),
            ("ttft_s", "First token · s"),
            ("useful_s", "Useful event · s"),
        ]
    if x.protocol == history.VERSION:
        metrics.append(("decode_tps", "Client decode tok/s"))
    charts = []
    for key, label in metrics:
        eligible = rows
        if key == "decode_tps":
            eligible = [
                group for group in rows if not any(a.metrics.get("reasoning_tokens") for a in group)
            ]
        if bars := _bars(eligible, key):
            charts.append(
                f'<input type="radio" name="metric" id="{key}" {"checked" if not charts else ""}><label for="{key}">{label}</label><div class="bars">{bars}</div>'
            )
    if charts:
        out.append('<div class="tabs">' + "".join(charts) + "</div>")
    else:
        out.append(
            "<p>No comparable chart data. See the evidence below for coverage and exclusions.</p>"
        )
    return "".join(out)


def _timeline(r: Run, side: str):
    if (
        not r.protocol.startswith(("parallel-", "foreground-"))
        or not r.duration_s
        or r.duration_s <= 0
    ):
        return ""
    out = []
    for a in r.attempts[:_LIMIT]:
        segments = []
        for i in range(64):
            start, end = (a.metrics.get(f"{k}_{i}_s") for k in ("dispatch", "complete"))
            if start is None or end is None:
                break
            if 0 <= start <= end <= r.duration_s:
                segments.append(
                    f'<i title="{start:.3f} – {end:.3f} s" style="left:{start / r.duration_s:.4%};width:{(end - start) / r.duration_s:.4%}"></i>'
                )
        if segments:
            out.append(
                f'<div class="row"><code>{escape(a.key)}</code><span>{"".join(segments)}</span></div>'
            )
    if not out:
        return ""
    return f'<section class="timeline {side}"><h2>{side} · Concurrent requests</h2><p>Client HTTP intervals from 0 to {r.duration_s:.2f} s. Overlap on the server is unverified.</p>{"".join(out)}</section>'


def render(x: Run, y: Run | None = None):
    md = (
        MarkdownIt("commonmark", {"html": False})
        .enable("table")
        .disable(["link", "image", "autolink"])
    )
    runs = [("A", x)] + ([("B", y)] if y else [])
    title = "Run comparison" if y else "Run report"
    body = [
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>{title} · {escape(x.profile)} · spark-eval</title><style>{_STYLE.read_text()}</style></head>
    <body><main><header><b>spark-eval</b><a href="#evidence">Full evidence ↓</a></header>
    <h1>{title}</h1><p>{escape(" / ".join(dict.fromkeys(r.protocol for _, r in runs)))}</p>
    <div class="cards">"""
    ]
    body.extend(_card(r, side) for side, r in runs)
    body.append("</div>")
    if y:
        left, right = history.dimensions(x), history.dimensions(y)
        changes = [k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k)]
        for key in (
            "model",
            "engine",
            "effort",
            "reasoning",
            "mapped_effort",
            "speculation",
            "cache",
            "temperature",
            "limit",
            "concurrency",
            "compact_at",
        ):
            if key in changes:
                body.append(
                    f"<p><b>{key}</b> · {escape(history.fmt(left.get(key)))} → {escape(history.fmt(right.get(key)))}</p>"
                )
        if changes:
            body.append(
                f'<p>Review all <a href="#evidence">{len(changes)} changed dimensions</a> before attributing a difference to one setting.</p>'
            )
    body.append(_charts(x, y))
    body.extend(_timeline(r, side) for side, r in runs)
    body.append('<h2 id="evidence">Full evidence</h2>')
    reports = [("Comparison", history.compare(x, y))] if y else []
    reports.extend((f"{side} · {r.profile}", history.report(r)) for side, r in runs)
    for i, (name, report) in enumerate(reports):
        # Long soaks can generate millions of table cells. Keep the complete evidence
        # while avoiding a Markdown token tree and a browser DOM node per cell.
        detail = (
            md.render(report) if len(report) <= _TABLE_LIMIT else f"<pre>{escape(report)}</pre>"
        )
        body.append(
            f"<details {'open' if i == 0 else ''}><summary>{escape(name)}</summary><article>{detail}</article></details>"
        )
    body.append(
        "<footer>spark-eval · Offline report · A dash indicates missing or ineligible evidence.</footer></main></body></html>"
    )
    return "\n".join(body)


def register(app: typer.Typer):
    @app.command("html")
    def html(
        ctx: typer.Context,
        first: str,
        second: Annotated[str | None, typer.Argument()] = None,
        output: Path | None = None,
    ):
        """Write one self-contained report for RUN or a comparison for A B."""
        try:
            x = history.read(ctx.obj, first)
            y = history.read(ctx.obj, second) if second else None
            name = x.id + ("-vs-" + y.id if y else "") + ".html"
            path = output or ctx.obj / "reports" / name
            if path.suffix.lower() != ".html":
                raise ValueError
            history.atomic(path, render(x, y), create=True)
        except FileExistsError:
            raise typer.BadParameter(
                "Choose a new --output path. The file already exists."
            ) from None
        except (ValueError, OSError, KeyError, IndexError):
            raise typer.BadParameter(
                "Check saved run IDs and the destination .html path."
            ) from None
        typer.echo(str(path))
