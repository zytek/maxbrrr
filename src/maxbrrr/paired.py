"""One Mac controller, one Lima guest, two independent operator-managed deployments."""

import json
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from threading import Event

import typer
from typer.core import TyperGroup

from . import history, parallel, quality_budget, repeats, replay, runner, single, tasks
from .domain import Run, identifier, safe_alias

_ERRORS = (
    typer.BadParameter,
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    OSError,
    subprocess.SubprocessError,
    replay.ReplayError,
)


def replay_options(root: Path, source: str):
    """Use the ordinary replay plan and CLI conversions, without running a job."""
    from . import cli

    old = history.read(root, source)
    bundle = replay.load(root, old)
    args = replay._options(root, old, bundle)
    harness = replay._resolve_harness(old, None, None)
    if any(a.case.startswith(("private-", "pack-")) for a in old.attempts):
        raise replay.ReplayError("Private tasks cannot be sent to a guest.")
    group = typer.main.get_command(cli.app)
    if not isinstance(group, TyperGroup):
        raise TypeError
    with group.commands["run"].make_context("run", args[1:]) as ctx:
        options = {
            k: v for k, v in ctx.params.items() if v is not None and k in runner.Job.model_fields
        }
    options.update(pair_entropy=bundle.entropy, harness=harness or "stock")
    if old.settings.get("telemetry"):
        options["telemetry"] = True
    return options


def fresh_options(
    suite: str, seed: int | None, timeout: float | None, smoke: bool, original: bool = False
):
    if suite == "single-repair":
        suite = "single-repair-quick"
    if suite == "context-curve" or suite == "task":
        raise replay.ReplayError("Use a saved run to pair an individual task or context curve.")
    if suite not in (*repeats.SUITES, "speed", "stability", *parallel.SUITES):
        raise replay.ReplayError("Unknown suite.")
    sampled = suite in repeats.SUITES
    if seed is not None and not sampled:
        raise replay.ReplayError("Use --seed only for sampled workloads.")
    coding = suite in (*tasks.SUITES, *single.SUITES, *parallel.SUITES, "journey")
    unified = not original and suite not in quality_budget.DIAGNOSTICS
    if unified and timeout not in (None, quality_budget.TIMEOUT):
        raise replay.ReplayError("Use --original for custom timeouts.")
    return {
        "suite": suite,
        "unified": unified,
        "seed": seed,
        "unseeded": sampled and seed is None,
        "pair_entropy": secrets.token_hex(32),
        "smoke": smoke,
        "timeout": quality_budget.TIMEOUT if unified else timeout or (600.0 if coding else 90.0),
    }


def plan(root: Path, destinations, options):
    plans = []
    for side, (target, profile, evidence, spec) in zip(
        ("left", "right"), destinations, strict=True
    ):
        if safe_alias(target) != target:
            raise replay.ReplayError("Use public target aliases.")
        try:
            job, files = runner.prepare_job(
                root, profile, target, evidence=evidence, server_spec=spec, **options
            )
        except replay.ReplayError:
            raise
        except _ERRORS:
            raise replay.ReplayError(
                f"Check {side} target, profile, review, evidence, inventory and staged files."
            ) from None
        plans.append((job, files))
    (a, first), (b, second) = plans
    if a.target == b.target or a.endpoint.address == b.endpoint.address:
        raise replay.ReplayError(
            "Choose two distinct LAN hosts. Aliases and ports on one address share a host."
        )
    if (
        a.source != b.source
        or a.revision != b.revision
        or any(
            first[name] != second.get(name)
            for name in first
            if name.startswith(("results/", ".local/"))
        )
    ):
        raise replay.ReplayError("Source or replay changed during preparation.")
    if a.timeout != b.timeout:
        raise replay.ReplayError("Paired jobs require matching task deadlines.")
    if a.concurrency > 2:
        raise replay.ReplayError("Two targets share at most four qualified guest workers.")
    return plans


def overlap(a: Run, b: Run):
    """Approximate guest wall overlap, not server-side or GPU concurrency."""
    if not a.ended or not b.ended or not a.duration_s or not b.duration_s:
        return None
    x, y = (datetime.fromisoformat(t).timestamp() for t in (a.ended, b.ended))
    return max(0.0, min(x, y) - max(x - a.duration_s, y - b.duration_s))


def compare(folder: Path, a: Run, b: Run):
    if (
        a.id == b.id
        or a.protocol != b.protocol
        or not a.evidence.get("input_digest")
        or a.evidence["input_digest"] != b.evidence.get("input_digest")
        or a.settings.get("seed") != b.settings.get("seed")
    ):
        raise replay.ReplayError("Pair inputs or seed differ. Both results retained separately.")
    elapsed = overlap(a, b)
    note = (
        f"Estimated timed overlap on the shared guest was {elapsed:.1f} s."
        if elapsed
        else "No verified timed overlap. Treat these runs as separate observations."
    )
    typer.echo(note)
    history.atomic(folder / "comparison.md", note + "\n\n" + history.compare(a, b), create=True)
    typer.echo(f"Compare with brrr compare {a.id} {b.id}")


def launch(root: Path, plans, pair: str):
    jobs = [job for job, _ in plans]
    width = 2 if jobs[0].suite == "stability" else jobs[0].concurrency
    folder = root / ".local/pairs" / pair
    history.atomic(folder / "jobs.json", json.dumps([j.id for j in jobs]), create=True)
    typer.echo(f"Pair {pair} · left {jobs[0].id} · right {jobs[1].id}")
    # Stage and qualify both before starting either. Even validation requires
    # a successful quick capacity check for the combined width.
    prefixes = [runner.stage_job(root, job, files) for job, files in plans]
    checked = runner.qualification(prefixes[0], width * 2, quick=True)
    if not jobs[0].smoke:
        runner.require_qualification(root, jobs[0].source, checked, width * 2)
    typer.echo(
        "Launching both jobs. Interrupt detaches the controller. Check runner status before retrying."
    )
    results = {}
    codes = []
    stop = Event()
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            futures = {
                pool.submit(runner.execute_job, root, job, prefix, stop=stop): job
                for job, prefix in zip(jobs, prefixes, strict=True)
            }
            for future in as_completed(futures):
                job = futures[future]
                try:
                    code = future.result()
                    rid = (runner.jobdir(root, job.id) / "collected").read_text()
                    run = history.read(root, rid)
                    if (
                        run.change != pair
                        or run.settings.get("target") != job.target
                        or run.settings.get("shared_runner") != "lima-pair-v1"
                        or run.parent != job.inputs
                        or run.settings.get("seed") != job.seed
                        or replay.load(root, run).entropy != job.pair_entropy
                    ):
                        raise ValueError
                except _ERRORS:
                    typer.echo(
                        f"{job.target} unavailable or unverified. Inspect runner status --id {job.id} before retrying.",
                        err=True,
                    )
                    codes.append(2)
                    continue
                results[job.id] = run
                codes.append(code if code in (0, 1) else 2)
                passed = sum(attempt.status == "pass" for attempt in run.attempts)
                typer.echo(f"{job.target} · {rid} · {passed}/{len(run.attempts)} passed")
        finally:
            stop.set()
    if len(results) == 2:
        compare(folder, results[jobs[0].id], results[jobs[1].id])
    return max(codes)


def command(
    ctx: typer.Context,
    left_target: str = typer.Option(...),
    left_profile: str = typer.Option(...),
    right_target: str = typer.Option(...),
    right_profile: str = typer.Option(...),
    suite: str | None = None,
    inputs: str | None = None,
    seed: int | None = typer.Option(None, min=0, max=repeats.MAX_SEED),
    timeout: float | None = typer.Option(None, min=0.01, max=7200),
    original: bool = False,
    concurrency: int | None = None,
    smoke: bool = False,
    left_evidence: Path | None = None,
    right_evidence: Path | None = None,
    left_server_spec: Path | None = None,
    right_server_spec: Path | None = None,
    dry_run: bool = False,
):
    """Run a fresh --suite or replay --inputs RUN concurrently on two LAN hosts via Lima."""
    try:
        if concurrency is not None and (
            inputs
            or suite not in (*parallel.QUALITY_WIDTHS, *parallel.SUITES)
            or concurrency not in (1, 2)
        ):
            raise replay.ReplayError(
                "Use C1 or C2 for fresh quality queues or load tests. Replays inherit the saved width."
            )
        if inputs:
            if suite is not None or timeout is not None or seed is not None or smoke or original:
                raise replay.ReplayError(
                    "--inputs inherits suite, seed, timeout and validation mode."
                )
            options = replay_options(ctx.obj, inputs)
        elif suite:
            options = fresh_options(suite, seed, timeout, smoke, original)
            if concurrency == 2:
                if original and suite in parallel.QUALITY_WIDTHS:
                    raise replay.ReplayError("Concurrent quality runs require unified limits.")
                options.update(concurrency=2)
        else:
            raise replay.ReplayError("Choose --suite or --inputs RUN.")
        pair = "paired-" + identifier()
        plans = plan(
            ctx.obj,
            [
                (left_target, left_profile, left_evidence, left_server_spec),
                (right_target, right_profile, right_evidence, right_server_spec),
            ],
            dict(options, change=pair),
        )
        job = plans[0][0]
        typer.echo(f"{job.suite} · seed {job.seed} · validation {job.smoke} · shared Lima guest")
        if dry_run:
            typer.echo("Local plan only. No staging, guest qualification or live checks.")
            return
        raise typer.Exit(launch(ctx.obj, plans, pair))
    except replay.ReplayError as exc:
        typer.echo(str(exc), err=True)
    except _ERRORS:
        typer.echo(
            "Pair setup or collection failed. Check source, provisioning and runner job IDs.",
            err=True,
        )
    raise typer.Exit(2)
