"""Offline checks for operator-observed service telemetry. Never edit a run."""

import hashlib
import itertools
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import ConfigDict, Field

from . import history, infernix_log
from .domain import Label, Record, Run, digest

app = typer.Typer(no_args_is_help=True, help="Import and inspect private service observations.")
app.command("infernix")(infernix_log.command)
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Count = Annotated[int, Field(ge=0, le=2**63 - 1)]


class Strict(Record):
    model_config = ConfigDict(strict=True)


class Sample(Strict):
    utc_ms: Count
    service: Label
    storage: Literal["nfs", "local", "mixed"] | None = None
    manifest_sha256: SHA | None = None
    memory_mib: Count | None = None
    event: Literal["guard_stop", "oom", "crash", "restart"] | None = None


class Request(Strict):
    job: Label
    ordinal: Annotated[int, Field(ge=1)]
    body_sha256: SHA
    reasoning_tokens: Count | None = None
    thinking_budget: Count | None = None
    forced_close: bool | None = None
    cached_tokens: Count | None = None
    accepted: Count | None = None
    drafted: Count | None = None


class Sidecar(Strict):
    version: int = Field(ge=1, le=1)
    run: Label
    launch_id: Label
    clock_error_ms: Count
    expected_storage: Literal["nfs", "local", "mixed"] | None = None
    expected_manifest_sha256: SHA | None = None
    samples: list[Sample] = Field(min_length=2)
    requests: list[Request]


def _utc_ms(value: str) -> float:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("missing timezone")
    return stamp.timestamp() * 1000


def summary(run: Run, data: Sidecar) -> dict:
    if data.run != run.id or data.launch_id != run.evidence.get("launch_id") or not run.ended:
        raise ValueError("identity mismatch")
    start, end = _utc_ms(run.created), _utc_ms(run.ended)
    samples = data.samples
    intervals = [b.utc_ms - a.utc_ms for a, b in itertools.pairwise(samples)]
    if end < start or min(intervals) <= 0 or samples[0].utc_ms > end or samples[-1].utc_ms < start:
        raise ValueError("invalid timeline")
    issues = []
    if (
        samples[0].utc_ms + data.clock_error_ms > start
        or samples[-1].utc_ms - data.clock_error_ms < end
    ):
        issues.append("incomplete_window")
    if max(intervals) > 15000:
        issues.append("heartbeat_gap")
    if len({s.service for s in samples}) != 1:
        issues.append("service_changed")
    events = sorted({s.event for s in samples if s.event})
    issues.extend(events)
    first, last = samples[0], samples[-1]
    for attr in ("manifest_sha256", "storage"):
        if not getattr(first, attr) or not getattr(last, attr):
            issues.append("unknown_" + attr)
        if len({getattr(s, attr) for s in samples if getattr(s, attr)}) > 1:
            issues.append("changed_" + attr)
        expected_value = getattr(data, "expected_" + attr)
        if expected_value is not None and any(
            getattr(s, attr) is not None and getattr(s, attr) != expected_value for s in samples
        ):
            issues.append("unexpected_" + attr)
    jobs = {a.key: a for a in run.attempts}
    if not jobs or len(jobs) != len(run.attempts):
        raise ValueError("unknown job set")
    grouped: dict[str, list[Request]] = defaultdict(list)
    for row in data.requests:
        if row.job not in jobs or row.ordinal != len(grouped[row.job]) + 1:
            raise ValueError("unknown or unordered request")
        if row.accepted is not None and row.drafted is not None and row.accepted > row.drafted:
            raise ValueError("invalid draft counts")
        grouped[row.job].append(row)
    verified = []
    missing = 0
    for key, job in jobs.items():
        rows = grouped[key]
        pi = run.settings.get("timing") == "pi-json-v1"
        expected = job.metrics.get("bridge_requests") if pi else 1
        if not job.request_hash or not rows or len(rows) != expected:
            missing += 1
            continue
        actual = (
            hashlib.sha256(b"".join(bytes.fromhex(r.body_sha256) for r in rows)).hexdigest()
            if pi
            else rows[0].body_sha256
        )
        if actual != job.request_hash:
            raise ValueError("request mismatch")
        verified.extend(rows)
    if missing:
        issues.append("incomplete_request_coverage")

    budgets = sorted({r.thinking_budget for r in verified if r.thinking_budget is not None})
    budget = run.settings.get("thinking_budget_tokens", run.evidence.get("thinking_budget"))
    if any(
        row.thinking_budget is not None
        and (expected := jobs[row.job].metrics.get(f"requested_thinking_{row.ordinal}", budget))
        is not None
        and row.thinking_budget != expected
        for row in verified
    ):
        issues.append("thinking_budget_mismatch")

    def total(field: str):
        values = [getattr(row, field) for row in verified]
        if not values or missing or None in values:
            return None
        return sum(values)

    accepted, drafted = total("accepted"), total("drafted")
    return {
        "sidecar_version": 1,
        "run": run.id,
        "source_digest": digest(data.model_dump()),
        "issues": issues,
        "max_gap_ms": max(intervals),
        "clock_error_ms": data.clock_error_ms,
        "peak_sampled_mib": max(
            (s.memory_mib for s in samples if s.memory_mib is not None), default=None
        ),
        "memory_samples": sum(s.memory_mib is not None for s in samples),
        "samples": len(samples),
        "storage_before": first.storage,
        "storage_after": last.storage,
        "manifest_before": first.manifest_sha256,
        "manifest_after": last.manifest_sha256,
        "jobs": len(jobs),
        "unmatched_jobs": missing,
        "matched_requests": len(verified),
        "observed_thinking_budgets": budgets or None,
        "requests_with_budget": sum(r.thinking_budget is not None for r in verified),
        "reasoning_tokens": total("reasoning_tokens"),
        "forced_closes": total("forced_close"),
        "cached_tokens": total("cached_tokens"),
        "accepted": accepted,
        "drafted": drafted,
        "draft_acceptance": accepted / drafted if drafted and accepted is not None else None,
    }


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def _destination(root: Path, run: Run) -> Path:
    dest = root / ".local" / "sidecars" / (history.valid_id(run.id) + ".json")
    if dest.is_symlink() or dest.resolve() != root.resolve() / ".local" / "sidecars" / dest.name:
        raise ValueError("linked sidecar destination")
    return dest


def _load(path: Path) -> Sidecar:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("unsafe sidecar")
    return Sidecar.model_validate(json.loads(path.read_bytes(), object_pairs_hook=_unique))


def issues(root: Path, run: Run) -> list[str] | None:
    """Revalidate optional sidecar evidence when checking a coding campaign."""
    try:
        path = _destination(root, run)
        if not path.exists():
            return None
        return summary(run, _load(path))["issues"]
    except (ValueError, TypeError, OSError, RuntimeError, RecursionError, OverflowError):
        raise ValueError("Invalid service sidecar") from None


def _process(root: Path, run_id: str, source: Path | None):
    try:
        run = history.read(root, run_id)
        dest = _destination(root, run)
        data = _load(source or dest)
        report = summary(run, data)
        if source:
            history.atomic(dest, data.model_dump_json(), create=True)
    except (ValueError, TypeError, OSError, RuntimeError, RecursionError, OverflowError):
        typer.echo(
            "Missing, invalid, mismatched or already imported sidecar. Check run and launch evidence.",
            err=True,
        )
        raise typer.Exit(2) from None
    typer.echo(json.dumps(report, indent=2))
    if report["issues"]:
        raise typer.Exit(1)


@app.command("import")
def ingest(ctx: typer.Context, run: str, source: Path):
    """Validate an operator JSON export and retain it once under .local/sidecars."""
    _process(ctx.obj, run, source)


@app.command()
def report(ctx: typer.Context, run: str):
    """Revalidate stored evidence and emit a portable summary. Null means unknown."""
    _process(ctx.obj, run, None)
