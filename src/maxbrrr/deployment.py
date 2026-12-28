"""Offline deployment evidence. A client memory sample need not describe the server."""

import json
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import Field

from . import history, parallel, sidecar
from .domain import Label, Run, digest, safe_alias
from .sidecar import Count, Strict

app = typer.Typer(no_args_is_help=True, help="Assess serving memory and deployment evidence.")
Amount = Annotated[float, Field(ge=0, le=2**53)]
Positive = Annotated[float, Field(gt=0, le=2**53)]


class Sample(Strict):
    utc_ms: Count
    available_mib: Amount


class Observations(Strict):
    version: int = Field(ge=1, le=1)
    run: Label
    launch_id: Label
    created: str
    ended: str
    host: Literal["server", "evaluator"]
    ram_mib: Positive | None = None
    samples: list[Sample] | None = Field(default=None, min_length=2)
    clock_error_ms: Count | None = None
    swap_used_mib: Amount | None = None
    swap_in_pages: Count | None = None
    swap_out_pages: Count | None = None
    full_stall_us: Count | None = None
    oom_kills: Count | None = None
    event: Literal["guard_stop", "oom", "crash", "restart"] | None = None
    model_mib: Positive | None = None
    quantization: Label | None = None
    backend: Label | None = None
    idle_mib: Amount | None = None
    load_peak_mib: Amount | None = None
    steady_mib: Amount | None = None
    kv_mib: Amount | None = None
    load_s: Positive | None = None
    warmup_s: Amount | None = None
    estimated_peak_mib: Positive | None = None
    energy_j: Positive | None = None
    energy_scope: Literal["system", "accelerator"] | None = None


class Stored(Strict):
    run_digest: sidecar.SHA
    observations: Observations


def _destination(root: Path, run: Run) -> Path:
    path = root / ".local" / "deployments" / (history.valid_id(run.id) + ".json")
    if path.is_symlink() or path.resolve() != root.resolve() / ".local" / "deployments" / path.name:
        raise ValueError("linked destination")
    return path


def _read(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("unsafe evidence")
    return json.loads(path.read_bytes(), object_pairs_hook=sidecar._unique)


def _number(value: object, scale: int = 1):
    if isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= 2**63:
        return value / scale if scale != 1 else value
    return None


def _validate(run: Run, data: Observations, ram: float | None) -> None:
    if (
        data.run != run.id
        or data.launch_id != run.evidence.get("launch_id")
        or data.created != run.created
        or not run.ended
        or data.ended != run.ended
        or any(name and safe_alias(name) != name for name in (data.quantization, data.backend))
    ):
        raise ValueError("invalid identity")
    start, end = sidecar._utc_ms(data.created), sidecar._utc_ms(data.ended)
    if end <= start or (data.energy_j is None) != (data.energy_scope is None):
        raise ValueError("invalid energy window")
    if (data.samples is None) != (data.clock_error_ms is None):
        raise ValueError("missing clock bound")
    if data.host == "evaluator" and (
        run.settings.get("runner") == "lima-v1" or run.settings.get("shared_runner")
    ):
        raise ValueError("isolated evaluator")
    if data.full_stall_us is not None and data.full_stall_us > (end - start) * 1000 + 1:
        raise ValueError("stall exceeds window")
    if data.ram_mib and data.ram_mib != ram:
        raise ValueError("inventory mismatch")
    for value in (data.idle_mib, data.load_peak_mib, data.steady_mib):
        if value is not None and (ram is None or value > ram):
            raise ValueError("invalid host memory")
    if data.samples:
        stamps = [sample.utc_ms for sample in data.samples]
        if (
            not ram
            or any(sample.available_mib > ram for sample in data.samples)
            or any(b <= a for a, b in pairwise(stamps))
            or stamps[0] < start
            or stamps[-1] > end
        ):
            raise ValueError("invalid memory timeline")


def contradictions(issues: list[str]) -> bool:
    return any(
        name.startswith(("changed_", "unexpected_")) or name == "thinking_budget_mismatch"
        for name in issues
    )


def _verified(run: Run, blocked: bool):
    """Report one achieved context or queue width, never extrapolate from configuration."""
    if blocked or not run.ended or run.interrupted or run.conflicts or (run.duration_s or 0) <= 0:
        return None, None
    if run.protocol == "context-curve-v1":
        achieved = []
        for attempt in run.attempts:
            count = attempt.metrics.get("input_tokens")
            if (
                attempt.status == "pass"
                and not attempt.error
                and attempt.target
                and attempt.target > 0
                and type(count) is int
                and count > 0
                and (attempt.metrics.get("output_tokens") or 0) > 0
                and abs(count - attempt.target) <= max(256, attempt.target * 0.03)
                and not {
                    "size_unverified",
                    "off_target",
                    "failed_prefix",
                    "missing_usage",
                    "over_cap",
                    "unexpected_reuse",
                }.intersection(attempt.flags)
            ):
                achieved.append(count)
        return max(achieved, default=None), None
    width = run.settings.get("concurrency")
    if (
        run.protocol in {suite + "-v1" for suite in parallel.SUITES}
        and type(width) is int
        and width in (1, 2, 4, 8)
        and width <= len(run.attempts)
        and type(run.evidence.get("client_peak")) is int
        and parallel.valid_queue(run)
        and all(
            not a.error
            and all(
                (a.metrics.get(key) or 0) > 0
                for key in ("requests", "input_tokens", "output_tokens")
            )
            for a in run.attempts
        )
    ):
        return None, width
    return None, None


def _client(run: Run):
    machine = run.machine
    return {
        "headroom_mib": _number(machine.get("host_available_kib_min"), 1024),
        "service_peak_mib": _number(machine.get("service_sampled_bytes_max"), 2**20),
        "swap_used_mib": _number(machine.get("host_swap_used_kib_max"), 1024),
        "swap_in_pages": _number(machine.get("host_pswpin")),
        "swap_out_pages": _number(machine.get("host_pswpout")),
        "full_stall_us": _number(machine.get("host_memory_psi_full_us")),
        "oom_kills": _number(machine.get("host_oom_kill")),
    }


def _memory(run: Run, data: Observations | None, client: dict, issues: list[str]):
    machine = run.machine
    local = data is not None and data.host == "evaluator"
    ram = _number(machine.get("server_ram_mib")) or None
    if local and (client_ram := _number(machine.get("ram_mib"))):
        if ram and client_ram != ram:
            raise ValueError("host mismatch")
        ram = client_ram
    if data:
        ram = ram or data.ram_mib
        _validate(run, data, ram)
    source = None
    headroom = gap = samples = None
    if data and data.samples:
        source = "operator"
        samples = len(data.samples)
        headroom = min(s.available_mib for s in data.samples)
        start, end = sidecar._utc_ms(data.created), sidecar._utc_ms(data.ended)
        error = data.clock_error_ms or 0
        stamps = [start, *(s.utc_ms for s in data.samples), end]
        gap = max(b - a for a, b in pairwise(stamps)) + 2 * error
        if gap > 15000:
            issues.append("memory_sample_gap")
        if max(stamps[1] - start, end - stamps[-2]) + error > (end - start) / 4:
            issues.append("incomplete_memory_window")
    if (
        local
        and client["headroom_mib"] is not None
        and (headroom is None or client["headroom_mib"] < headroom)
    ):
        if headroom is not None:
            issues.append("lower_local_headroom")
            gap = None
        source = "local"
        headroom = client["headroom_mib"]
        samples = _number(machine.get("host_samples"))
        if not samples or samples < 2:
            issues.append("incomplete_local_memory")
    if headroom is not None and ram and headroom > ram:
        raise ValueError("memory exceeds capacity")
    peak = ram - headroom if ram and headroom is not None else None
    if peak is None:
        issues.append("missing_host_memory")

    counters = {}
    for key in ("swap_used_mib", "swap_in_pages", "swap_out_pages", "full_stall_us", "oom_kills"):
        value = getattr(data, key) if data else None
        if local and client[key] is not None:
            # Preserve pressure and incidents observed by either source.
            if value is not None and value != client[key]:
                issues.append("counter_disagreement")
            value = max(value or 0, client[key])
        counters[key] = value
    if data and data.event:
        issues.append(data.event)
    if counters["oom_kills"]:
        issues.append("host_oom")
    if counters["swap_in_pages"] or counters["swap_out_pages"]:
        issues.append("swap_activity")
    if counters["full_stall_us"]:
        issues.append("memory_stall")
    if headroom == 0:
        issues.append("no_headroom")
    if any(
        counters[k] is None
        for k in ("swap_in_pages", "swap_out_pages", "full_stall_us", "oom_kills")
    ):
        issues.append("incomplete_pressure_counters")
    if local and machine.get("host_counter_reset"):
        issues.append("counter_reset")
    return {
        "memory_source": source,
        "ram_mib": ram,
        "peak_mib": peak,
        "headroom_mib": headroom,
        "memory_samples": samples,
        "max_gap_ms": gap,
        "evaluator": client,
        **counters,
    }


def _assess(root: Path, run: Run, data: Observations | None) -> dict:
    issues = history.incidents(run)
    client = _client(run)
    memory = _memory(run, data, client, issues)
    service = client["service_peak_mib"] if data and data.host == "evaluator" else None
    path = sidecar._destination(root, run)
    if path.exists():
        observed = sidecar.summary(run, sidecar._load(path))
        if observed["peak_sampled_mib"] is not None:
            service = observed["peak_sampled_mib"]
        issues.extend(observed["issues"])
        if observed["memory_samples"] != observed["samples"]:
            issues.append("incomplete_service_memory")
    if (
        not run.ended
        or run.interrupted
        or (run.duration_s or 0) <= 0
        or not run.attempts
        or any(a.status in {"pending", "running", "error", "interrupted"} for a in run.attempts)
    ):
        issues.append("incomplete_run")
    if run.conflicts:
        issues.append("run_conflict")
    incident = bool(
        history.incidents(run)
        or {"service_changed", "oom", "host_oom", "crash", "restart", "guard_stop"}.intersection(
            issues
        )
    )
    estimate = data.estimated_peak_mib if data else None
    if incident:
        status = "incident"
    elif {"swap_activity", "memory_stall", "no_headroom"}.intersection(issues):
        status = "pressure"
    elif memory["peak_mib"] is None and service is None:
        status = "estimated_only" if estimate else "unknown"
    elif issues:
        status = "incomplete"
    else:
        status = "observed"
    context, width = _verified(run, incident or contradictions(issues))
    ram = memory["ram_mib"]
    return {
        "deployment_version": 1,
        "run": run.id,
        "status": status,
        "issues": sorted(set(issues)),
        "source_digest": digest(data.model_dump()) if data else None,
        **memory,
        "service_peak_mib": service,
        "load_headroom_mib": ram - data.load_peak_mib
        if data and data.load_peak_mib is not None
        else None,
        "declared_context": _number(run.settings.get("context")),
        "engine_context": _number(
            run.evidence.get("runtime_context") or run.evidence.get("context")
        ),
        "verified_context": context,
        "verified_concurrency": width,
        "estimated_headroom_mib": ram - estimate if ram and estimate else None,
        **{
            key: getattr(data, key) if data else None
            for key in (
                "model_mib",
                "quantization",
                "backend",
                "idle_mib",
                "load_peak_mib",
                "steady_mib",
                "kv_mib",
                "load_s",
                "warmup_s",
                "estimated_peak_mib",
                "energy_j",
                "energy_scope",
            )
        },
    }


def summary(root: Path, run: Run) -> dict:
    """Read optional evidence without writing to the original run or requiring a network."""
    try:
        path = _destination(root, run)
        data = None
        if path.exists():
            stored = Stored.model_validate(_read(path))
            if stored.run_digest != digest(run.model_dump()):
                raise ValueError("run changed")
            data = stored.observations
        return _assess(root, run, data)
    except (ValueError, TypeError, OSError, RuntimeError, RecursionError, OverflowError):
        raise ValueError("Invalid deployment evidence") from None


def _process(root: Path, run_id: str, source: Path | None, as_json: bool):
    try:
        run = history.read(root, run_id)
        if source:
            data = Observations.model_validate(_read(source))
            result = _assess(root, run, data)
            stored = Stored(run_digest=digest(run.model_dump()), observations=data)
            encoded = stored.model_dump_json()
            if len(encoded.encode()) > 32 * 1024**2:
                raise ValueError("oversized evidence")
            history.atomic(_destination(root, run), encoded, create=True)
        else:
            result = summary(root, run)
    except (ValueError, TypeError, OSError, RuntimeError, RecursionError, OverflowError):
        typer.echo(
            "Missing, invalid, mismatched or already imported deployment evidence.", err=True
        )
        raise typer.Exit(2) from None
    if as_json:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"Deployment v1 · {run.id} · {result['status']}")
        typer.echo("Serving host, sampled across the run. Missing values are unknown.")
        for key, value in result.items():
            if key not in {
                "deployment_version",
                "run",
                "status",
                "issues",
                "source_digest",
                "evaluator",
            }:
                typer.echo(f"{key:26} {history.fmt(value)}")
        typer.echo("Evaluator only")
        for key, value in result["evaluator"].items():
            typer.echo(f"{key:26} {history.fmt(value)}")
        typer.echo("Issues  " + (", ".join(result["issues"]) or "none"))


@app.command("import")
def ingest(ctx: typer.Context, run: str, source: Path, as_json: bool = False):
    """Attach private operator measurements once to a completed run."""
    _process(ctx.obj, run, source, as_json)


@app.command()
def report(ctx: typer.Context, run: str, as_json: bool = False):
    """Assess one run. Verified concurrency denotes client overlap only."""
    _process(ctx.obj, run, None, as_json)
