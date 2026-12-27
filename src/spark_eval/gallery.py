"""Private, inert review of selected attempts. Never serve or execute artifacts."""

import base64
import hashlib
import json
import math
import stat
from html import escape
from pathlib import Path
from tempfile import mkdtemp

import typer

from . import app_cases, history, phases
from .domain import Attempt, Run, digest

HEAD = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Private review · spark-eval</title><style>
body{max-width:1260px;margin:auto;padding:2rem;color:#203341;background:#f2f5f6;font:16px/1.5 system-ui}
main{background:white;border:1px solid #ccd7da;padding:1.6rem;border-radius:12px}
h1,h2,p{overflow-wrap:anywhere}a{color:#07556b}nav{display:flex;gap:1em;flex-wrap:wrap}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:1rem}
img{width:100%;height:auto}figure{margin:0}summary{cursor:pointer;font-weight:600;padding:.6rem 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:1rem;background:#edf3f4;max-height:58vh;overflow:auto}
.fail,.error,.interrupted{color:#a12729}.pass{color:#00634b}
li{margin:.4em 0;overflow-wrap:anywhere}small{color:#475963}
</style><body><p><strong>spark-eval</strong> · Private review · Keep local</p>"""


def _read(path: Path, expected: str | None = None, limit: int = 2**20) -> bytes | None:
    try:
        if path.resolve() != path:
            return None
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            return None
        raw = path.read_bytes()
        if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
            return None
        return raw
    except (OSError, RuntimeError):
        return None


def _timeline(raw: bytes | None) -> str:
    lines = []
    first = None
    tools = {}
    for line in (raw or b"").split(b"\n"):
        if line == b"--- stderr ---":
            break
        if not line:
            continue
        try:
            stamp, data = line.split(b"\t", 1)
            t = int(stamp) / 1e9
            if not math.isfinite(t):
                raise ValueError
            if first is None:
                first = t
            event = json.loads(data)
            kind = event["type"]
            if kind not in (
                "tool_execution_start",
                "tool_execution_end",
                "compaction_start",
                "compaction_end",
                "auto_retry_start",
                "agent_settled",
            ):
                continue
            tool = event.get("toolName", "")
            if tool not in ("read", "write", "edit", "bash", ""):
                tool = "other"
            outcome = "failed" if event.get("isError") is True else ""
            if event.get("testCommandV1") is True:
                tool += " (test)"
            call = event.get("toolCallId")
            if call and kind == "tool_execution_start":
                tools[call] = tool
            elif call and kind == "tool_execution_end":
                tool = tools.pop(call, tool)
            lines.append(f"+{t - first:.3f}s  {kind}  {tool} {outcome}".strip())
            if len(lines) >= 500:
                lines.append("Timeline truncated")
                break
        except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
            return "Timeline unavailable"
    return "\n".join(lines) or "No recorded tool timeline"


def _text(title: str, raw: bytes | None) -> str:
    value = "Unavailable, oversized or unverified" if raw is None else raw.decode(errors="replace")
    return f"<details><summary>{title}</summary><pre>{escape(value)}</pre></details>"


def _card(root: Path, r: Run, a: Attempt) -> str:
    key = history.valid_id(a.key)
    folder = root / ".local/tasks" / r.id / key
    single = r.protocol.startswith(("single-", "context-curve"))
    standalone = root / ".local/answers" / r.id
    prompt = standalone / (key + ".prompt") if single else folder / "prompt.txt"
    answer = standalone / (key + ".txt") if single else folder / "answer.txt"
    out = [
        f"<main><small>{escape(r.id)} · {escape(r.protocol)} · {escape(r.profile)} · {escape(r.model)}</small>",
        f'<h1>{escape(key)} · <span class="{a.status}">{a.status}</span></h1>',
        f"<p>{escape(a.error or '')} {escape(' · '.join(a.flags))}</p>",
    ]
    observations = {
        "elapsed_s": "Elapsed",
        "validated_s": "Through grading",
        "first_useful_s": "First useful",
        "visible_s": "First text",
        "first_visible_s": "First text",
        **phases.COLUMNS,
    }
    values = [
        f"{label} {history.fmt(a.metrics[k])}s"
        for k, label in observations.items()
        if a.metrics.get(k) is not None
        and (not k.startswith("phase_") or a.metrics.get("phase_version") == 1)
    ]
    out.append("<p>" + (" · ".join(values) or "Timing unavailable") + "</p>")
    out.append(
        f"<p>Output tokens {history.fmt(a.metrics.get('output_tokens'))} · reasoning tokens {history.fmt(a.metrics.get('reasoning_tokens'))}</p>"
    )
    failures = [name for name, ok in history.observed_checks(a).items() if not ok]
    if failures:
        out.append("<h2>Failed checks</h2><ul>")
        for k in failures:
            description = app_cases.DESCRIPTIONS.get(a.case, {}).get(k, "")
            out.append(f"<li>{escape(k)} {escape(description)}</li>")
        out.append("</ul>")
    elif not a.checks:
        out.append("<p>Check evidence unavailable</p>")
    if r.settings.get("grader") == "application-v1":
        out.append("<section>")
        for name, label in (("before", "Initial render"), ("after", "After interactions")):
            image = _read(folder / (name + ".jpg"), a.outcomes.get(name + "_hash", ""))
            content = "Screenshot unavailable or unverified"
            if image and image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9"):
                content = f'<img alt="{label}" src="data:image/jpeg;base64,{base64.b64encode(image).decode()}">'
            out.append(f"<figure><figcaption>{label}</figcaption>{content}</figure>")
        out.append("</section>")
        out.append(
            _text(
                "Submitted source",
                _read(folder / "application.txt", a.outcomes.get("source_hash", "")),
            )
        )
    out.append(_text("Task prompt", _read(prompt)))
    if r.protocol == "journey-v1":
        raw = _read(answer)
        if raw is not None and digest(raw.decode(errors="replace")) != a.answer_hash:
            raw = None
    else:
        raw = _read(answer, a.answer_hash or "")
    out.append(_text("Answer", raw))
    if not single and r.protocol != "application-single-v1":
        out.append(
            _text("Patch", _read(folder / "changes.patch", a.outcomes.get("patch_hash", "")))
        )
        trace = folder / ("trace" if r.protocol == "journey-v1" else "trace.bin")
        if r.protocol == "sessions-v1":
            trace = folder.parent / (history.valid_id(a.case) + ".trace")
        out.append(
            _text(
                "Tool timeline from first trace event",
                _timeline(_read(trace, limit=8 * 2**20)).encode(),
            )
        )
    out.append(_text("Grader log", _read(folder / "grader.log")))
    return "".join(out) + "</main>"


def build(root: Path, runs: list[Run]) -> Path:
    root = root.resolve()
    target = root / ".local/gallery"
    if target.resolve() != target:
        raise ValueError("linked gallery")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="review-", dir=target))
    items = [(r, a) for r in runs for a in r.attempts]
    index = [
        HEAD,
        "<main><h1>Attempt gallery</h1><p>Only saved evidence is shown. Missing or changed artifacts may be unavailable.</p><ol>",
    ]
    for i, (r, a) in enumerate(items):
        history.valid_id(r.id)
        index.append(
            f'<li><a href="{i}.html">{escape(a.key)} · {escape(r.profile)} · {escape(r.id)}</a> <strong class="{a.status}">{a.status}</strong></li>'
        )
        nav = '<nav><a href="index.html">All attempts</a>'
        for j, label in ((i - 1, "Previous"), (i + 1, "Next")):
            if 0 <= j < len(items):
                nav += f'<a href="{j}.html">{label}</a>'
        history.atomic(
            directory / f"{i}.html",
            HEAD + nav + "</nav>" + _card(root, r, a) + "</body></html>",
            create=True,
        )
    path = directory / "index.html"
    history.atomic(path, "".join(index) + "</ol></main></body></html>", create=True)
    return path


def command(ctx: typer.Context, ids: list[str]):
    """Create a private offline gallery for explicit saved RUN IDs."""
    try:
        path = build(ctx.obj, [history.read(ctx.obj, key) for key in ids])
    except (ValueError, OSError, RuntimeError):
        raise typer.BadParameter("Check saved run IDs and private gallery directory.") from None
    typer.echo(path)
