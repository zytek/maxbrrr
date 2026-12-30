"""Client-only evaluation. No command starts or reconfigures an inference server."""

import asyncio
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown

from . import (
    app_cases,
    application,
    archive,
    assessment,
    bandwidth,
    benchmark_plan,
    campaign,
    capture,
    coding,
    config,
    decisions,
    deployment,
    gallery,
    hard,
    history,
    inventory,
    judge,
    matrix,
    openrouter,
    paired,
    parallel,
    quality_budget,
    reliability,
    repeats,
    replay,
    research,
    sessions,
    sidecar,
    single,
    tasks,
    upstream,
    viewer,
    width,
    workloads,
)
from . import harness as treatments
from . import runner as lima
from .domain import WIDTH_LIMITS, Run, digest, safe_alias

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False, add_completion=False)
app.add_typer(deployment.app, name="deployment")
app.command("plan")(benchmark_plan.command)
app.command("matrix")(matrix.command)
app.command("gallery")(gallery.command)
baselines = typer.Typer(no_args_is_help=True)
app.add_typer(baselines, name="baseline")
app.add_typer(repeats.app, name="repeat")
app.add_typer(campaign.app, name="campaign")
app.add_typer(archive.app, name="archive")
app.add_typer(assessment.app, name="assessment")
app.add_typer(coding.app, name="coding")
app.add_typer(width.app, name="width")
app.add_typer(research.app, name="research")
app.add_typer(lima.app, name="runner")
app.add_typer(sidecar.app, name="sidecar")
app.command("replay")(replay.command)
app.command("paired")(paired.command)
app.command()(bandwidth.bandwidth)
viewer.register(app)
judge.register(app)
capture.register(app)
upstream.register(app)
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
    *,
    task=None,
    timeout=60.0,
    change=None,
    parent=None,
    trials=None,
    seconds=None,
    retry=None,
    telemetry=False,
    service=None,
    engine_log=None,
    limit=8192,
    thinking_budget=None,
    pi_app_limit=None,
    sizes=None,
    level=None,
    sweeping=False,
    concurrency=1,
    compact_at=None,
    padding=0,
    server_spec=None,
    smoke=False,
    seed=None,
    unseeded=False,
    inputs=None,
    harness="stock",
    guest_job=None,
    unified=False,
):
    name, p = config.load_profile(root, profile, url, model)
    queued = suite in parallel.QUALITY_WIDTHS and concurrency != 1
    if queued and concurrency not in parallel.QUALITY_WIDTHS[suite]:
        fail("Unsupported quality queue width.")
    if unified:
        timeout, limit = quality_budget.TIMEOUT, quality_budget.OUTPUT
    if queued and (not unified or trials not in (None, 1)):
        fail("Concurrent quality runs require one trial and unified limits.")
    if unified and (pi_app_limit is not None or thinking_budget is not None):
        fail("Use --original for custom application budgets.")
    if unified and p.openrouter:
        fail(
            "OpenRouter cannot enforce the local thinking allowance. Use --original for a hosted reference."
        )
    if pi_app_limit is not None and (suite != "application" or pi_app_limit not in (16384, 32768)):
        fail("--pi-app-limit requires application and either 16384 or 32768.")
    if thinking_budget is not None and (
        suite not in ("application-single", "application")
        or p.openrouter
        or (level or p.reasoning) in ("off", "template")
        or not 0 < thinking_budget < ((pi_app_limit or 16384) if suite == "application" else limit)
    ):
        fail(
            "Use a positive thinking budget below the reply cap on local app suites with an explicit reasoning effort."
        )
    if suite in WIDTH_LIMITS:
        from .peer_probe import _endpoint

        if not unified or p.openrouter or p.api_key():
            fail("The diagnostic panel requires local, credential-free quality-v1 runs.")
        if concurrency not in WIDTH_LIMITS[suite] or type(seed) is not int or not 0 <= seed < 2**31:
            fail(f"{suite} requires an explicit seed and width in {WIDTH_LIMITS[suite]}.")
        _endpoint(guest_job.endpoint.url if guest_job else p.url)
    router_key = openrouter.key(p.url) if p.openrouter and suite else None
    if p.openrouter:
        if guest_job or evidence or telemetry or service or engine_log or server_spec:
            fail("Use OpenRouter locally without launch evidence, telemetry or server inventory.")
        if suite == "stability" or retry or (task and task.startswith(("private-", "pack-"))):
            fail("OpenRouter requires a bounded public workload.")

    if guest_job:
        p.url = guest_job.endpoint.url
    if harness not in treatments.VARIANTS or (
        harness != "stock"
        and suite
        not in (
            *tasks.SUITES,
            "task",
            "sessions",
            "journey",
            "parallel-agent",
            "mixed-agent",
            *WIDTH_LIMITS,
        )
    ):
        fail("Unsupported harness.")
    review = research.read(root, p) if p.review else None
    if guest_job and suite and not smoke and (not review or not evidence):
        fail(
            "Scored Lima runs require a reviewed profile and fresh launch evidence. Use --smoke for validation."
        )
    if retry and retry[0].settings.get("seed_override"):
        seed = retry[0].settings.get("seed")
        if seed is not None and (type(seed) is not int or not 0 <= seed <= repeats.MAX_SEED):
            fail("Invalid diagnostic seed.")
        unseeded = seed is None
    if seed is not None:
        p.sampling["seed"] = seed
    elif unseeded:
        p.sampling.pop("seed", None)
    speed = suite in ("speed", "stability", "parallel-speed", "foreground")
    async with config.profile_client(timeout, p) as http:
        observed = await config.discover(http, p)
        if router_key:
            http.headers["Authorization"] = "Bearer " + router_key
        if evidence:
            config.attest(evidence, p, observed)
        intended = config.settings(p, speed, timeout)
        if review:
            mode = "off" if speed else (level or p.reasoning)
            if mode not in review.modes:
                if sweeping:
                    return None
                fail("Unsupported reasoning level in review.")
            intended.update(mapped_effort=review.modes[mode], mapping="reviewed", adapter=p.adapter)
            observed.update(review_digest=digest(review.model_dump()))
            if evidence:
                research.launch_evidence(
                    evidence, p, review, observed, mode, suite=suite, unified=unified
                )
        if unified:
            quality_budget.require_dry_off(p.engine, p.model, observed.get("recipe_dry_multiplier"))
        if seed is not None or unseeded:
            intended["seed_override"] = True
        intended["timing"] = (
            "sse-read-v2" if speed or suite in ("agent-probe", "tool-decisions") else "pi-json-v1"
        )
        intended["usage"] = (
            "openai-completion"
            if speed or suite in ("agent-probe", "tool-decisions")
            else "pi-message"
        )
        if suite in single.SUITES:
            requested = level or p.reasoning
            mapped = review.modes.get(requested) if review else single.effort(p, requested)
            known = any(
                q in p.model.lower().replace("-", "").replace(".", "") for q in ("qwen4", "qwen38")
            )
            if not mapped and sweeping and level:
                return None
            if (
                requested != "template"
                and not mapped
                and (level or (known and p.engine != "generic"))
            ):
                fail("Unsupported reasoning level for this engine and model.")
            intended.update(
                timing="sse-read-v1",
                usage="openai-completion",
                grader="python-v2",
                reasoning=requested,
                mapped_effort=mapped or requested,
                mapping="reviewed" if review else ("known" if mapped else "unverified"),
                limit=limit,
            )
            if suite == "context-curve":
                intended["sizes_tokens"] = ",".join(map(str, single.context_targets(sizes)))
        elif suite and not speed and p.reasoning == "template":
            fail("Template-default effort is available for standalone diagnostics only.")
        if suite in (
            *tasks.SUITES,
            "task",
            "sessions",
            "journey",
            "diagnostic",
            "parallel-agent",
            "mixed-agent",
            *WIDTH_LIMITS,
        ):
            intended["harness"] = harness
            if harness != "stock":
                intended["harness_digest"] = treatments.fingerprint(harness)
            ctx_limit = observed.get("context") or p.context
            if (
                suite == "application"
                and (pi_app_limit or thinking_budget)
                and type(ctx_limit) is not int
            ):
                fail("An explicit Pi application budget requires a known context.")
            if type(ctx_limit) is int:
                if pi_app_limit and pi_app_limit > ctx_limit // 4:
                    fail("Pi app limit exceeds one quarter of model context.")
                intended["pi_output_limit"] = min(pi_app_limit or 16384, ctx_limit // 4)
            intended["pi_version"] = config.pi_version()
            intended["tools"] = "read-bash-edit-write"
            intended["controlled"] = True
            intended["bridge"] = "sse-validated-v2"
        if (
            suite in ("application", "application-single", "width-app")
            or (suite == "task" and task in application.CASES)
            or (retry and retry[0].settings.get("grader") in app_cases.GRADERS)
        ):
            intended["grader"] = app_cases.GRADER
            if suite == "application-single":
                intended["timing"] = "sse-read-v2"
            if thinking_budget is not None:
                if evidence and observed.get("thinking_budget") != thinking_budget:
                    fail("The requested thinking budget differs from launch evidence.")
                if suite == "application" and thinking_budget >= int(
                    str(intended["pi_output_limit"])
                ):
                    fail("The thinking budget must fit within the Pi reply cap.")
                intended["thinking_budget_tokens"] = thinking_budget
            if not await application.preflight():
                fail(
                    "Application grader unavailable. Install the pinned guest browser with ops/lima/browser.sh."
                )
        if suite in ("repository", "width-repository") or (
            suite == "task" and task in tasks.SUITES["repository"]
        ):
            intended["grader"] = "repository-v1"
        if suite == "repository-hard" or (
            suite == "task" and task in tasks.SUITES["repository-hard"]
        ):
            intended["grader"] = hard.VERSION
        if unified:
            agent = intended["timing"] == "pi-json-v1"
            if agent:
                quality_budget.check_context(observed.get("context") or p.context)
            intended.update(
                quality_budget.settings(agent=agent, thinking=intended["reasoning"] != "off")
            )
            if queued:
                intended["concurrency"] = concurrency
        if retry and retry[0].settings.get("grader") in ("repository-v1", *hard.GRADERS):
            if retry[0].settings.get("grader") == "repository-hard-v1":
                fail("Use the original evaluator to recheck repository-hard-v1.")
            intended["grader"] = retry[0].settings["grader"]
        if unified:
            intended["reply_validation"] = "usage-v2"
        if p.openrouter:
            intended["reasoning_stream"] = "text-details-v2"
            requested = intended["reasoning"]
            intended["wire_effort"] = {"off": "none", "template": None}.get(
                str(requested), requested
            )
            intended["mapping"] = "unverified"
            supported = observed.get("catalog_efforts")
            wire = intended["wire_effort"]
            if suite and wire and isinstance(supported, str) and wire not in supported.split(","):
                if sweeping:
                    return None
                fail("Requested effort is absent from the OpenRouter catalog. Inspect the profile.")
        if telemetry or service or engine_log:
            intended.update(
                telemetry=True, service_monitor=bool(service), log_monitor=bool(engine_log)
            )
        if smoke:
            intended["purpose"] = "validation"
        problems = config.conflicts(p, intended, observed)
        if suite is None:
            typer.echo(
                json.dumps(
                    {
                        "profile": name,
                        "machine": inventory.attach(config.machine(), p.url, None),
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
        machine_info = inventory.attach(config.machine(), p.url, server_spec)
        if retry:
            original, losses = retry
            if original.machine.get("inventory_version") and inventory.dimensions(
                original.machine
            ) != inventory.dimensions(machine_info):
                fail("Diagnostic inventory has changed. Check the client and server snapshot.")
            if (name, p.engine, safe_alias(p.model), intended) != (
                original.profile,
                original.engine,
                original.model,
                original.settings,
            ):
                fail("Diagnostic profile has changed. Run a fresh comparison.")
            for key in (
                *config.CRITICAL,
                *(k for k in original.evidence if k.startswith("runtime_")),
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
        elif suite in parallel.SUITES:
            intended["concurrency"] = concurrency
            attempts = parallel.plan(root, suite, concurrency, intended.get("seed"))
        elif suite in single.SUITES:
            attempts = single.plan(suite, trials or 1, limit, sizes)
        elif suite == "stability":
            intended.update(concurrency=2, budget_s=seconds or 600)
            attempts = []
        elif suite == "journey":
            from . import journey

            intended["grader"] = "queue-v1"
            attempts = journey.plan(root)
        elif suite == "sessions":
            if padding or compact_at:
                ceiling = observed.get("context") or p.context
                if (
                    type(ceiling) is not int
                    or padding * 1024 + 4096 + min(16384, ceiling // 4) > ceiling
                    or (
                        compact_at is not None
                        and not 1024 <= compact_at <= ceiling - min(16384, ceiling // 4)
                    )
                ):
                    fail("Check session padding, available context and compaction threshold.")
                intended.update(compact_at=compact_at, padding_k=padding)
            attempts = sessions.plan(padding)
        elif suite == "speed":
            attempts = workloads.speed_plan()
        elif suite == "tool-decisions":
            attempts = decisions.plan()
        elif suite == "agent-probe":
            attempts = workloads.probe_plan()
        else:
            attempts = tasks.select(root, suite, task, trials)
        if unified:
            quality_budget.configure_probes(suite, attempts)
        if parent:
            history.read(root, parent)
        if review and not smoke and suite is not None and problems:
            fail("Launch conflicts with the reviewed profile.")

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
            machine=machine_info,
        )
        if guest_job:
            r.evaluator = guest_job.revision
            r.settings.update(
                snapshot=guest_job.source,
                runner="lima-v1",
                controller=guest_job.controller,
                target=guest_job.target,
            )
        if guest_job and guest_job.pair_entropy:
            # A four-worker control occupies the whole guest, even when it uses
            # the same private input entropy as a paired two-worker run.
            if guest_job.concurrency <= 2:
                r.settings["shared_runner"] = "lima-pair-v1"
            prepared = await replay.prepare(
                root, r, inputs, http, p, pair_entropy=guest_job.pair_entropy
            )
        else:
            prepared = await replay.prepare(root, r, inputs, http, p)
        if guest_job:
            history.atomic(root / "allocated", r.id, create=True)
        console.print("Run", r.id)
        if problems:
            console.print("Exploratory only. Configuration conflicts:", ", ".join(problems))

        save = history.checkpointer(root, r)

        save()
        start = time.perf_counter()
        try:
            from contextlib import AsyncExitStack

            async with AsyncExitStack() as stack:
                stack.enter_context(prepared)
                stack.enter_context(treatments.activate(harness))
                if review and not smoke and not speed and suite != "agent-probe":
                    await research.preflight(
                        http, p.model_copy(update={"reasoning": mode}), r.evidence
                    )
                    save()
                    if r.evidence["preflight"] == "blocked":
                        r.conflicts.append("preflight")
                        for attempt in r.attempts:
                            attempt.status, attempt.error = "error", "preflight"
                        r.duration_s = 0.0
                        fail(
                            "Preflight failed due to transport, leakage or contradictory reasoning. See run evidence."
                        )
                if telemetry or service or engine_log:
                    from .telemetry import monitor

                    await stack.enter_async_context(monitor(r, http, p, service, engine_log))
                stack.enter_context(quality_budget.direct_requests(unified))
                start = time.perf_counter()
                if suite in parallel.SUITES or queued:
                    await parallel.run(root, r, http, p, timeout, save, concurrency)
                elif suite in single.SUITES:
                    await single.run(root, r, http, p, timeout, save)
                elif suite == "stability":
                    from .stability import stability

                    await stability(r, http, p, timeout, save, seconds or 600)
                elif suite == "journey":
                    from . import journey

                    await journey.run(root, r, p, timeout, save)
                elif suite == "sessions":
                    await sessions.run(root, r, p, timeout, save)
                elif speed:
                    await workloads.speed(r, http, p, timeout, save)
                elif suite == "tool-decisions":
                    await decisions.run(r, http, p, timeout, save)
                elif suite == "agent-probe":
                    await workloads.probe(r, http, p, timeout, save)
                else:
                    await tasks.agent(root, r, p, timeout, save)
                if r.duration_s is None:
                    r.duration_s = time.perf_counter() - start
        except BaseException:
            r.interrupted = True
            raise
        finally:
            if r.duration_s is None:
                r.duration_s = time.perf_counter() - start
            quality_budget.track(r)
            history.finish(root, r)
        if sweeping:
            return r
        display(history.report(r))
        if not r.attempts or any(a.status != "pass" for a in r.attempts) or history.incidents(r):
            raise typer.Exit(1)
        if (suite in (*single.SUITES, *parallel.SUITES, "sessions") or queued) and r.conflicts:
            raise typer.Exit(1)


def dispatch(*args, **kwargs):
    try:
        backend = kwargs.pop("runner", "local")
        target = kwargs.pop("target", None)
        if backend == "lima":
            root, profile, url, model, evidence, *rest = args
            if (
                not profile
                or not target
                or url
                or model
                or kwargs.pop("service", None)
                or kwargs.pop("engine_log", None)
            ):
                fail(
                    "Use a named --profile and LAN --target with Lima. Local service and engine log monitors are unavailable."
                )
            raise typer.Exit(
                lima.launch(
                    root,
                    profile,
                    target,
                    suite=rest[0] if rest else None,
                    evidence=evidence,
                    **kwargs,
                )
            )
        if backend != "local" or target:
            fail("Use --runner lima with --target, or local without a target.")
        return asyncio.run(execute(*args, **kwargs))
    except (replay.ReplayError, openrouter.RouteError) as exc:
        fail(str(exc))
    except subprocess.SubprocessError:
        fail("Lima connection or provisioning failed. Check runner status before retrying.")
    except (ValueError, KeyError, OSError) as exc:
        # Never echo third-party response data, Pydantic inputs or OS paths.
        if type(exc) is ValueError and str(exc) in (
            "Insufficient context for the unified Pi reply allowance.",
            "review identity changed",
            "unsupported effort",
            "sampling differs from reviewed recipe",
            "incomplete launch evidence",
            "Qwen4 Infernix requires verified DRY multiplier zero.",
            "launch does not match review",
            "missing launch identity",
            "unverified adapter",
            "tool preflight failed",
            "profile must match selected LAN target",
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
def machine(python_env: Path | None = None, save: Path | None = None):
    """Show portable host specs. Optionally add an engine environment and save a server snapshot."""
    try:
        info = config.machine()
        if python_env:
            info.update(inventory.engine_env(python_env))
        payload = json.dumps(info, indent=2, sort_keys=True) + "\n"
        if save:
            history.atomic(save, payload, create=True)
        typer.echo(payload, nl=False)
    except (ValueError, OSError):
        fail("Invalid environment or unavailable snapshot destination. Choose a new file.")


@app.command()
def inspect(
    ctx: typer.Context,
    profile: ProfileArg = None,
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
    runner: str = "local",
    target: str | None = None,
):
    """Check advertised model and serving limits without requesting generation."""
    dispatch(ctx.obj, profile, url, model, evidence, runner=runner, target=target)


@app.command()
def run(
    ctx: typer.Context,
    suite: str,
    task: Annotated[str | None, typer.Argument()] = None,
    profile: ProfileArg = None,
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
    runner: str = "local",
    target: str | None = None,
    inputs: str | None = None,
    harness: str = "stock",
    unified: bool = typer.Option(
        True, "--unified/--original", help="Use shared quality limits or legacy suite settings."
    ),
    timeout: float | None = typer.Option(None, min=0.01, max=7200),
    change: str | None = typer.Option(None, help="Short label for the intended change"),
    seed: int | None = typer.Option(
        None,
        min=0,
        max=repeats.MAX_SEED,
        help="Request one seed on every generation in this run. Effect unverified.",
    ),
    unseeded: bool = typer.Option(
        False, "--unseeded", help="Omit the profile seed on every generation."
    ),
    parent: str | None = typer.Option(None, help="Link a rerun to its original run ID"),
    trials: int | None = typer.Option(
        None, min=1, max=20, help="Workload repetitions, confirmation needs at least two"
    ),
    seconds: int | None = typer.Option(
        None, min=1, max=86400, help="Stability duration, default 600"
    ),
    limit: int | None = typer.Option(None, min=1, max=131072),
    pi_app_limit: int | None = typer.Option(
        None, help="Pi application tokens per reply, 16384 (default) or 32768."
    ),
    thinking_budget: int | None = typer.Option(
        None,
        min=1,
        max=131071,
        help="Request a thinking token cap inside the reply cap for local app suites.",
    ),
    sizes: str | None = typer.Option(
        None, help="Comma-separated targets in Ki tokens or exact tokens with a t suffix"
    ),
    telemetry: bool = False,
    service: str | None = None,
    engine_log: Path | None = None,
    server_spec: Path | None = None,
    smoke: bool = False,
    concurrency: int | None = None,
    compact_at: int | None = typer.Option(None, min=1024, help="Pi sessions threshold in tokens"),
    padding: int = typer.Option(
        0, min=0, max=240, help="Approximate Ki tokens of extra work for session B"
    ),
):
    """Run application, application-single, parallel-speed, parallel-agent, mixed-agent, width-study, width-panel, width-holdout, width-repository, width-app, foreground, speed, agent-probe, tool-decisions, stability, sessions, journey, screen, expansion, repository, repository-hard, task ID, quality, agent, repairs, full, confirmation, single-coding, single-repair[-quick/-standard/-full/-variants] or context-curve."""
    if (compact_at or padding) and suite != "sessions":
        fail("Use compaction and padding options with sessions.")
    if sizes and suite != "context-curve" or limit and suite not in single.SUITES:
        fail("--sizes applies to context-curve and --limit to standalone suites only.")
    if suite == "single-repair":
        suite = "single-repair-quick"
    if suite in parallel.QUALITY_WIDTHS:
        widths = parallel.QUALITY_WIDTHS[suite]
        if concurrency is not None and (
            concurrency not in widths or (concurrency > 1 and trials not in (None, 1))
        ):
            fail(f"Use {suite} at widths {widths} with one trial per concurrent job.")
    elif concurrency is not None and (
        suite not in parallel.SUITES or concurrency not in parallel.WIDTHS
    ):
        fail(
            "Use --concurrency 1, 2, 3, 4 or 8 with parallel-speed, parallel-agent, mixed-agent or foreground."
        )
    coding = suite in (*tasks.SUITES, "task", *single.SUITES, *parallel.SUITES)
    if (
        not coding
        and suite
        not in ("speed", "agent-probe", "tool-decisions", "sessions", "journey", "stability")
    ) or (suite == "task") != bool(task):
        fail("Invalid suite or task. See run --help.")
    if (
        (seconds and suite != "stability")
        or (trials and (not coding or suite in parallel.SUITES))
        or (suite == "confirmation" and trials == 1)
    ):
        fail("Invalid suite limits. Confirmation requires at least two trials.")
    if (seed is not None and unseeded) or (
        (seed is not None or unseeded) and suite not in repeats.SUITES
    ):
        fail("Use either --seed or --unseeded on sampled workloads only.")
    unified = unified and suite not in quality_budget.DIAGNOSTICS and not (padding or compact_at)
    if unified and (
        timeout not in (None, quality_budget.TIMEOUT) or limit not in (None, quality_budget.OUTPUT)
    ):
        fail("Use --original for custom timeouts or output limits.")
    if suite in parallel.QUALITY_WIDTHS and (concurrency or 1) > 1 and not unified:
        fail("Concurrent quality runs require unified limits.")
    if change:
        change = safe_alias(change)
    dispatch(
        ctx.obj,
        profile,
        url,
        model,
        evidence,
        suite,
        task=task,
        inputs=inputs,
        harness=harness,
        runner=runner,
        target=target,
        seed=seed,
        unseeded=unseeded,
        unified=unified,
        timeout=quality_budget.TIMEOUT
        if unified
        else timeout or (600.0 if coding or suite == "journey" else 90.0),
        change=change,
        parent=parent,
        trials=trials,
        seconds=seconds,
        telemetry=telemetry,
        service=service,
        engine_log=engine_log,
        server_spec=server_spec,
        smoke=smoke,
        limit=quality_budget.OUTPUT if unified else limit or 8192,
        thinking_budget=thinking_budget,
        pi_app_limit=pi_app_limit,
        sizes=sizes,
        concurrency=concurrency or 1,
        compact_at=compact_at,
        padding=padding,
    )


@app.command("tasks")
def list_tasks(ctx: typer.Context):
    """List installed repair tasks."""
    for name in (
        *tasks.fixtures(ctx.obj),
        *tasks.SUITES["application"],
        *tasks.SUITES["repository"],
        *tasks.SUITES["repository-hard"],
    ):
        typer.echo(name)


@app.command("failures")
def failures(ctx: typer.Context, ids: list[str], as_json: bool = False):
    """Explain non-passes from selected saved IDs offline, without opening private traces."""
    try:
        if len(set(ids)) != len(ids):
            raise ValueError
        runs = [history.read(ctx.obj, key) for key in ids]
    except (OSError, ValueError):
        fail("Supply distinct, valid saved run IDs.")
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "version": "failure-evidence-v1",
                    "runs": ids,
                    "non_passes": list(reliability.failure_rows(runs)),
                },
                indent=2,
            )
        )
    else:
        typer.echo("\n".join(reliability.diagnostics(runs)))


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
def recheck(
    ctx: typer.Context,
    reference: str,
    candidate: str,
    side: str = typer.Option(...),
    url: URL = None,
    model: Model = None,
    evidence: Evidence = None,
    service: str | None = None,
    engine_log: Path | None = None,
    server_spec: Path | None = None,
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
        timeout=original.settings["timeout_s"],
        change="diagnostic",
        parent=original.id,
        retry=(original, losses),
        unified=original.settings.get("quality_budget") == quality_budget.VERSION,
        service=service,
        engine_log=engine_log,
        server_spec=server_spec,
        smoke=original.settings.get("purpose") == "validation",
        telemetry=bool(original.settings.get("telemetry")),
    )


@app.command("import")
def import_reports(ctx: typer.Context, kind: str, source: Path = typer.Option(...)):
    """Import December legacy-vllm envelopes and retain matched answers privately."""
    from .legacy import import_legacy

    if kind != "legacy-vllm":
        fail("Supported import format is legacy-vllm.")
    try:
        for r in import_legacy(ctx.obj, source):
            typer.echo(history.summary(r))
    except (ValueError, OSError, KeyError):
        fail("Invalid or conflicting December archive.")


@app.command()
def regrade(ctx: typer.Context, id: str, grader: str = "python-v2"):
    """Regrade a standalone run or all original December imports offline."""
    from . import grading

    root = ctx.obj
    if grader != grading.VERSION:
        fail("Unsupported grader.")
    try:
        originals = (
            [
                history.read(root, path.stem)
                for path in sorted((root / "results").glob("legacy-dec-*.json"))
            ]
            if id == "all"
            else [history.read(root, id)]
        )
        if not originals:
            fail("No matching records.")
        results = []
        for original in originals:
            r = asyncio.run(grading.regrade(root, original))
            results.append(r)
            typer.echo(history.summary(r))
        if id == "all":
            from .efficiency import archive

            report = archive(results)
            history.atomic(root / "reports" / f"archive-{results[0].id}.md", report, create=True)
            display(report)
        else:
            display(history.report(results[0]))
        if any(a.status == "error" for r in results for a in r.attempts):
            raise typer.Exit(1)
    except (ValueError, OSError, KeyError):
        fail("Missing or unsupported record, fixture or answer archive.")


@app.command()
def sweep(
    ctx: typer.Context,
    axis: str,
    profile: str = typer.Option(...),
    suite: str = "single-repair-quick",
    levels: str | None = None,
    limits: str | None = None,
    timeout: float = typer.Option(600, min=0.01, max=7200),
    trials: int = typer.Option(1, min=1, max=20),
    telemetry: bool = False,
    service: str | None = None,
    engine_log: Path | None = None,
    server_spec: Path | None = None,
    smoke: bool = False,
    evidence: Evidence = None,
):
    """Repeat one standalone suite, varying reasoning effort or completion budget."""
    from . import efficiency
    from .domain import identifier

    if (
        axis not in ("reasoning", "budget")
        or suite not in single.SUITES
        or (levels and axis != "reasoning")
        or (limits and axis != "budget")
    ):
        fail("Use reasoning --levels or budget --limits with a standalone suite.")
    if suite == "single-repair":
        suite = "single-repair-quick"
    if axis == "reasoning" and levels is None:
        try:
            _, p = config.load_profile(ctx.obj, profile, None, None)
            modes = (
                research.read(ctx.obj, p).modes
                if p.review
                else {
                    k: v
                    for k in ("off", "low", "medium", "high", "xhigh")
                    if (v := single.effort(p, k))
                }
            )
        except (ValueError, KeyError, OSError):
            fail("Missing, invalid or mismatched profile or review.")
        levels = ",".join(research.distinct_levels(modes))
        if not levels:
            fail("No supported effort levels. Review the model and engine first.")
    points = (
        (levels or "").split(",")
        if axis == "reasoning"
        else (limits or "2048,4096,8192,16384").split(",")
    )
    if (
        len(set(points)) != len(points)
        or len(points) > 20
        or any(
            (
                v not in ("off", "low", "medium", "high", "xhigh")
                if axis == "reasoning"
                else not v.isdecimal() or len(v) > 6 or not 1 <= int(v) <= 131072
            )
            for v in points
        )
    ):
        fail("Invalid or duplicate sweep points.")
    results = []
    for point in points:
        r = dispatch(
            ctx.obj,
            profile,
            None,
            None,
            evidence,
            suite,
            timeout=timeout,
            trials=trials,
            telemetry=telemetry,
            service=service,
            engine_log=engine_log,
            server_spec=server_spec,
            smoke=smoke,
            level=point if axis == "reasoning" else None,
            limit=int(point) if axis == "budget" else 8192,
            sweeping=True,
        )
        results.append(r)
    report = efficiency.sweep(axis, points, results)
    history.atomic(ctx.obj / "reports" / f"sweep-{identifier()}.md", report, create=True)
    display(report)
    if any(
        not r or r.conflicts or history.incidents(r) or any(a.status != "pass" for a in r.attempts)
        for r in results
    ):
        raise typer.Exit(1)
