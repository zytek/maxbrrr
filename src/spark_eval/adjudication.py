"""Private, offline human review. Immutable originals stay authoritative."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

import typer

from . import analysis_tasks, history, tasks
from .domain import Attempt, Label, Record, Run, digest, safe_alias, utc

RUBRIC = "semantic-v1"
Verdict = Literal["supported", "unsupported", "unresolved"]


class Decision(Record):
    rubric: Literal["semantic-v1"]
    reviewer: Label
    reason: Label
    verdict: Verdict
    evidence: str
    supersedes: str | None
    created: str


def _private(root: Path, *parts: str) -> Path:
    base = root.resolve() / ".local" / "adjudication"
    path = base.joinpath(*parts)
    if path.resolve() != path:
        raise ValueError
    return path


def _candidate(a: Attempt):
    return (
        a.case.endswith(("-clean", "-review", "-investigation"))
        and (a.status, a.error) in {("fail", "requirements"), ("error", "adjudication_pending")}
        and a.checks.get("edit_scope") is True
        and not all(a.checks.values())
    )


def _packet(root: Path, archive: Path, r: Run, a: Attempt):
    """Do not resolve model-supplied names. Reproduce v1 checks even for invalid JSON."""
    task = root.resolve() / "fixtures" / "analysis" / history.valid_id(a.case)
    source = archive.resolve() / ".local" / "tasks" / r.id / history.valid_id(a.key) / "answer.txt"
    if (
        not _candidate(a)
        or task.resolve() != task
        or tasks.fingerprint(task) != a.fixture
        or source.resolve() != source
        or not source.is_file()
        or source.stat().st_size > 1024**2
    ):
        raise ValueError
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != a.answer_hash:
        raise ValueError
    answer = raw.decode()
    checks, metrics = analysis_tasks.score(task, answer)
    if {"edit_scope": True, **checks} != a.checks or any(
        a.metrics.get(k) != v for k, v in metrics.items()
    ):
        raise ValueError
    packet = {
        "rubric": RUBRIC,
        "prompt": (task / "prompt.txt").read_text(),
        "workspace": {p.name: p.read_text() for p in (task / "workspace").iterdir()},
        "answer": answer,
    }
    # Bind the ticket to the entire source but expose no provenance to the reviewer.
    ticket = digest([r.model_dump(), a.key, packet])
    return ticket, json.dumps(packet, indent=2, ensure_ascii=True) + "\n"


def _append(path: Path, text: str):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        if path.read_text() != text:
            raise ValueError
    else:
        history.atomic(path, text, create=True)


def _chain(root: Path, ticket: str):
    previous = None
    verdict = "unresolved"
    folder = _private(root, "decisions", ticket)
    paths = sorted(folder.glob("*.json"))
    for i, path in enumerate(paths):
        if path.name != f"{i:06}.json" or path.is_symlink():
            raise ValueError
        data = json.loads(path.read_bytes())
        record = Decision.model_validate(data["decision"])
        if digest(record.model_dump()) != data["id"]:
            raise ValueError
        if record.supersedes != previous or record.evidence != ticket:
            raise ValueError
        previous = digest(record.model_dump())
        verdict = record.verdict
    return verdict, previous, len(paths)


def _collect(root: Path, archive: Path, ids: list[str], *, create: bool):
    if len(set(ids)) != len(ids):
        raise ValueError
    pending = []
    totals = Counter()
    for rid in ids:
        r = history.read(archive, rid)
        counts = Counter()
        if len({a.key for a in r.attempts}) != len(r.attempts):
            raise ValueError
        for a in r.attempts:
            if not _candidate(a):
                continue
            try:
                ticket, text = _packet(root, archive, r, a)
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                counts["unavailable"] += 1
                continue
            if create:
                _append(_private(root, "index", ticket + ".json"), json.dumps([r.id, a.key]))
                _append(_private(root, "packets", ticket + ".json"), text)
            verdict, _, _ = _chain(root, ticket)
            counts[verdict] += 1
            if verdict == "unresolved":
                pending.append(ticket)
        totals.update(counts)
        if not create:
            passed = sum(a.status == "pass" for a in r.attempts)
            typer.echo(
                f"{rid} · strict {passed}/{len(r.attempts)} · human assessment of flagged answers · {_summary(counts)}"
            )
    if create:
        for ticket in sorted(pending):
            typer.echo(f".local/adjudication/packets/{ticket}.json")
    typer.echo(f"Flagged {totals.total()} · {_summary(totals)}")


def _summary(counts: Counter):
    return " · ".join(
        f"{key} {counts[key]}" for key in ("supported", "unsupported", "unresolved", "unavailable")
    )


def queue(ctx: typer.Context, ids: list[str], archive: Path | None = None):
    """Prepare private blinded packets for failed, in-scope review and investigation answers."""
    try:
        _collect(ctx.obj, archive or ctx.obj, ids, create=True)
    except (OSError, ValueError, TypeError, KeyError):
        raise typer.BadParameter("Invalid runs or conflicting private review evidence.") from None


def decisions(ctx: typer.Context, ids: list[str], archive: Path | None = None):
    """Unblind per-run semantic adjudication beside unchanged strict results."""
    try:
        _collect(ctx.obj, archive or ctx.obj, ids, create=False)
    except (OSError, ValueError, TypeError, KeyError):
        raise typer.BadParameter("Cannot verify run or decision history.") from None


def adjudicate(
    ctx: typer.Context,
    ticket: str,
    verdict: Verdict,
    reviewer: str = typer.Option(...),
    reason: str = typer.Option(...),
    supersedes: str | None = None,
    archive: Path | None = None,
):
    """Append a human decision by ticket. Reviewer and reason are short labels."""
    root = ctx.obj
    archive = archive or root
    try:
        if not re.fullmatch("[0-9a-f]{64}", ticket) or any(
            safe_alias(v) != v for v in (reviewer, reason)
        ):
            raise ValueError
        rid, key = json.loads(_private(root, "index", ticket + ".json").read_text())
        r = history.read(archive, rid)
        (a,) = [v for v in r.attempts if v.key == key]
        expected, text = _packet(root, archive, r, a)
        if expected != ticket or _private(root, "packets", ticket + ".json").read_text() != text:
            raise ValueError
        _, prior, n = _chain(root, ticket)
        if supersedes != prior:
            raise ValueError
        record = Decision(
            rubric=RUBRIC,
            verdict=verdict,
            reviewer=reviewer,
            reason=reason,
            evidence=ticket,
            created=utc(),
            supersedes=prior,
        )
        history.atomic(
            _private(root, "decisions", ticket, f"{n:06}.json"),
            json.dumps({"decision": record.model_dump(), "id": digest(record.model_dump())}),
            create=True,
        )
        typer.echo(f"Recorded {digest(record.model_dump())} · strict results unchanged.")
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise typer.BadParameter(
            "Check evidence, ticket, aliases and prior decision digest."
        ) from None
