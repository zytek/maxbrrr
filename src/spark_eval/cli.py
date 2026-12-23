"""Client-only commands. Only inspect, record and run contact an endpoint."""

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown

from . import config, history, sessions, tasks, workloads
from .domain import Run, safe_alias

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False, add_completion=False)
baselines = typer.Typer(no_args_is_help=True)
app.add_typer(baselines, name="baseline")
console = Console(markup=False, highlight=False)
ProfileArg = Annotated[str | None, typer.Option("--profile", "-p")]
URL = Annotated[str | None, typer.Option("--url")]
Model = Annotated[str | None, typer.Option("--model")]
Evidence = Annotated[
    Path | None, typer.Option("--evidence", help="Local operator-verified runtime evidence TOML")
]


@app.callback()
def main(
    ctx: typer.Context,
    root: Path = typer.Option(
        Path("."), file_okay=False, help="Repository or evaluation data directory"
    ),
):
    ctx.obj = root.resolve()


def display(text: str):
    if console.is_terminal:
        console.print(Markdown(text))
    else:
        typer.echo(text)


def fail(message: str):
    typer.echo(message, err=True)
    raise typer.Exit(2)


async def execute(
    root: Path,
    profile,
    url,
    model,
    evidence,
    suite=None,
    task=None,
    timeout=60.0,
    change=None,
    parent=None,
    trials=None,
    seconds=None,
    retry=None,
):
    name, p = config.load_profile(root, profile, url, model)
    speed = suite in ("speed", "stability")
    async with config.client(timeout) as http:
        observed = await config.discover(http, p)
        if evidence:
            config.attest(evidence, p, observed)
        intended = config.settings(p, speed, timeout)
        intended["timing"] = (
            "sse-read-v1" if suite in ("speed", "agent-probe", "stability") else "pi-json-v1"
        )
        intended["usage"] = (
            "openai-completion" if suite in ("speed", "agent-probe", "stability") else "pi-message"
        )
        if suite in (*tasks.SUITES, "task", "sessions", "diagnostic"):
            intended["pi_version"] = config.pi_version()
            intended["tools"] = "read-bash-edit-write"
            intended["controlled"] = True
        problems = config.conflicts(p, intended, observed)
        if suite is None:
            typer.echo(
                json.dumps(
                    {
                        "profile": name,
                        "engine": p.engine,
                        "model": safe_alias(p.model),
                        "declared": p.model_dump(exclude={"url", "model", "engine"}),
                        "observed": observed,
                        "unknown": [k for k in config.CRITICAL if k not in observed],
                        "conflicts": problems,
                    },
                    indent=2,
                )
            )
            return
        if retry:
            original, losses = retry
            if (name, p.engine, safe_alias(p.model), intended) != (
                original.profile,
                original.engine,
                original.model,
                original.settings,
            ):
                fail("Diagnostic profile has changed. Run a fresh comparison.")
            for key in (
                *config.CRITICAL,
                "runtime_version",
                "runtime_git_commit",
                "runtime_commit",
            ):
                if original.evidence.get(key) is not None and original.evidence[
                    key
                ] != observed.get(key):
                    fail("Diagnostic runtime evidence has changed.")
            attempts = [
                tasks.select(root, "task", case, 1)[0].model_copy(update={"trial": i})
                for i in (1, 2)
                for case in sorted(losses)
            ]
            if any(a.fixture != losses[a.case] for a in attempts):
                fail("Diagnostic case has changed.")
        elif suite == "stability":
            intended.update(concurrency=2, budget_s=seconds or 600)
            attempts = []
        elif suite == "sessions":
            attempts = sessions.plan()
        elif suite == "speed":
            attempts = workloads.speed_plan()
        elif suite == "agent-probe":
            attempts = workloads.probe_plan()
        else:
            attempts = tasks.select(root, suite, task, trials)
        if parent:
            history.read(root, parent)
        r = Run(
            profile=name,
            engine=p.engine,
            model=safe_alias(p.model),
            protocol=suite + "-v1",
            evaluator=config.revision(),
            settings=intended,
            evidence=observed,
            conflicts=problems,
            attempts=attempts,
            change=change,
            parent=parent,
            machine=config.machine(),
        )
        console.print("Run", r.id)
        if problems:
            console.print("Exploratory only. Configuration conflicts:", ", ".join(problems))

        def save():
            history.checkpoint(root, r)

        save()
        start = time.perf_counter()
        try:
            if suite == "stability":
                from .stability import stability

                await stability(r, http, p, timeout, save, seconds or 600)
            elif suite == "sessions":
                await sessions.run(root, r, p, timeout, save)
            elif speed:
                await workloads.speed(r, http, p, timeout, save)
            elif suite == "agent-probe":
                await workloads.probe(r, http, p, timeout, save)
            else:
                await tasks.agent(root, r, p, timeout, save)
        except BaseException:
            r.interrupted = True
            raise
        finally:
            if r.duration_s is None:
                r.duration_s = time.perf_counter() - start
            history.finish(root, r)
        display(history.report(r))
        if not r.attempts or any(a.status != "pass" for a in r.attempts):
            raise typer.Exit(1)


def dispatch(*args):
    try:
        asyncio.run(execute(*args))
    except (ValueError, KeyError, OSError) as exc:
        # Never echo third-party response data, Pydantic inputs or OS paths.
        if type(exc) is ValueError and str(exc) in (
            "model mismatch",
            "model discovery unreachable",
            "empty model listing",
            "auto requires one advertised model",
            "runtime evidence changed",
            "runtime evidence expired",
            "conflicting runtime evidence",
            "runtime evidence identity mismatch",
            "use --profile or both --url and --model",
        ):
            fail(str(exc))
        fail(
            "Invalid or missing profile, evidence, reference or fixture. Check --root and endpoint settings."
        )


@app.command()
def inspect(
    ctx: typer.Context,
    profile: ProfileArg = None,
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
):
    """Check advertised model and serving limits without requesting generation."""
    dispatch(ctx.obj, profile, url, model, evidence)


@app.command()
def run(
    ctx: typer.Context,
    suite: str,
    task: Annotated[str | None, typer.Argument()] = None,
    profile: ProfileArg = None,
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
    timeout: float | None = typer.Option(None, min=0.01, max=7200),
    change: str | None = typer.Option(None, help="Short label for the intended change"),
    parent: str | None = typer.Option(None, help="Link a rerun to its original run ID"),
    trials: int | None = typer.Option(
        None, min=1, max=20, help="Pi workload repetitions, confirmation needs at least two"
    ),
    seconds: int | None = typer.Option(
        None, min=1, max=86400, help="Stability duration, default 600"
    ),
):
    """Run speed, agent-probe, stability, sessions, task ID, quality, agent, repairs, full or confirmation."""
    coding = suite in (*tasks.SUITES, "task")
    if (not coding and suite not in ("speed", "agent-probe", "sessions", "stability")) or (
        suite == "task"
    ) != bool(task):
        fail("Invalid suite or task. See run --help.")
    if (
        (seconds and suite != "stability")
        or (trials and not coding)
        or (suite == "confirmation" and trials == 1)
    ):
        fail("Invalid suite limits. Confirmation requires at least two trials.")
    if change:
        change = safe_alias(change)
    dispatch(
        ctx.obj,
        profile,
        url,
        model,
        evidence,
        suite,
        task,
        timeout or (600.0 if coding else 90.0),
        change,
        parent,
        trials,
        seconds,
    )


@app.command("tasks")
def list_tasks(ctx: typer.Context):
    """List installed repair tasks."""
    for name in tasks.fixtures(ctx.obj):
        typer.echo(name)


@app.command("history")
def list_history(ctx: typer.Context, profile: ProfileArg = None):
    """List saved reports, latest first."""
    for path in sorted((ctx.obj / "results").glob("*.json"), reverse=True):
        try:
            r = history.read(ctx.obj, path.stem)
        except (ValueError, OSError):
            typer.echo("Invalid result skipped.", err=True)
            continue
        if not profile or profile == r.profile:
            typer.echo(history.summary(r))
    for path in (ctx.obj / ".local" / "running").glob("*.json"):
        typer.echo("Unfinished checkpoint " + safe_alias(path.stem))


@app.command()
def compare(
    ctx: typer.Context,
    first: str,
    second: Annotated[str | None, typer.Argument()] = None,
    baseline: bool = False,
    engine: bool = False,
    save: bool = False,
):
    """Compare reference A to B or CANDIDATE --baseline [--engine]."""
    if baseline == bool(second) or (engine and not baseline):
        fail("Use A B or CANDIDATE --baseline [--engine]")
    try:
        x = history.read(ctx.obj, first)
        y = history.read(ctx.obj, second) if second else x
        if baseline:
            x = history.reference(ctx.obj, y, engine)
            if x is None:
                display("No matching baseline. Deltas unavailable.\n\n" + history.report(y))
                raise typer.Exit(1)
        text = history.compare(x, y)
        if save:
            history.atomic(ctx.obj / "reports" / f"{x.id}-vs-{y.id}.md", text)
        display(text)
    except (OSError, ValueError, KeyError, IndexError):
        fail("Invalid or missing run, scope or baseline evidence.")


@baselines.command("set")
def baseline_set(ctx: typer.Context, id: str, engine: bool = False):
    """Explicitly promote an eligible raw-speed run, overall or --engine."""
    try:
        r = history.read(ctx.obj, id)
        reasons = history.eligibility(r)
        if reasons:
            fail("Ineligible: " + ", ".join(reasons))
        prev = history.promote(ctx.obj, r, engine)
        typer.echo(f"{history.scope(r, engine)} {prev or 'unset'} → {id}")
    except (OSError, ValueError, KeyError, IndexError):
        fail("Invalid run, incompatible replacement or damaged reference.")


@app.command()
def cleanup(
    ctx: typer.Context,
    days: int = typer.Option(30, min=0),
    min_mib: float = typer.Option(0, min=0),
    apply: bool = False,
):
    """Preview removal of old private task artifacts. Use --apply to delete."""
    cutoff = time.time() - days * 86400
    for folder in (ctx.obj / ".local" / "tasks").glob("*"):
        if folder.is_symlink() or not folder.is_dir() or folder.stat().st_mtime > cutoff:
            continue
        try:
            run = history.read(ctx.obj, folder.name)
        except (ValueError, OSError):
            continue
        if not run.ended:
            continue
        size = sum(p.lstat().st_size for p in folder.rglob("*")) / 2**20
        if size >= min_mib:
            typer.echo(f"{run.id} {size:.2f} MiB")
            if apply:
                shutil.rmtree(folder)


@app.command()
def record(ctx: typer.Context, profile: str = typer.Option(...), kind: str = typer.Option("text")):
    """Capture one live text, reasoning or tool response privately for parser tests."""
    from .recording import record as capture

    try:
        path = asyncio.run(capture(ctx.obj, profile, kind))
        typer.echo("Private recording saved under .local/recordings/" + path.name)
    except (ValueError, OSError, TimeoutError):
        fail("Capture failed. Check the profile, endpoint and probe kind.")


@app.command()
def replay(path: Path):
    """Check a local recording offline without creating benchmark evidence."""
    from .recording import replay as check

    try:
        typer.echo(json.dumps(asyncio.run(check(path))))
    except (ValueError, TypeError, KeyError, OSError):
        fail("Recording unreadable or parser behavior changed.")


@app.command()
def recheck(
    ctx: typer.Context,
    reference: str,
    candidate: str,
    side: str = typer.Option(...),
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
):
    """Rerun paired Pi losses twice on the selected, already available side."""
    try:
        x = history.read(ctx.obj, reference)
        y = history.read(ctx.obj, candidate)
    except (OSError, ValueError):
        fail("Missing comparison records.")
    if side not in ("reference", "candidate") or x.protocol not in {
        s + "-v1" for s in (*tasks.SUITES, "task")
    }:
        fail("Use --side reference or --side candidate on a Pi task comparison.")
    losses = {
        a.case: a.fixture
        for a, b in history.matched(x, y)
        if a.status == "pass" and b.status == "fail"
    }
    if not losses:
        fail("No matched Pi losses to recheck.")
    original = x if side == "reference" else y
    profile = None if original.profile == "adhoc" else original.profile
    dispatch(
        ctx.obj,
        profile,
        url,
        model,
        evidence,
        "diagnostic",
        None,
        original.settings["timeout_s"],
        "diagnostic",
        original.id,
        None,
        None,
        (original, losses),
    )
