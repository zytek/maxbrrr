"""Private, keyed input recipes. No endpoint, executable or arbitrary path comes from a recipe."""

import asyncio
import inspect
import json
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated, Literal

import httpx
import typer
from pydantic import Field

from . import quality_budget
from .config import Profile
from .domain import WIDTH_LIMITS, WIDTH_PROTOCOLS, Label, Record, Run, digest


class ReplayError(ValueError):
    """Fixed diagnostics safe to print from the CLI."""


class Curve(Record):
    lines: int = Field(strict=True, gt=0, le=52429)
    calibration: Literal["tokenized_prefix", "estimated_prefix"]


class Bundle(Record):
    version: Literal[1] = 1
    entropy: str = Field(pattern=r"^[a-f0-9]{64}$")
    contract: str = Field(pattern=r"^[a-f0-9]{64}$")
    curves: dict[Label, Curve] = Field(default_factory=dict)


_active: ContextVar[Bundle | None] = ContextVar("input_bundle", default=None)


@contextmanager
def _activate(bundle: Bundle):
    token = _active.set(bundle)
    try:
        yield
    finally:
        _active.reset(token)


def challenge(key: str, size: int) -> str:
    """Different keys are independent of worker ordering. Never use for verifier nonces."""
    bundle = _active.get()
    if bundle is None:
        return secrets.token_hex(size)
    return digest([bundle.version, bundle.entropy, key, size])[: 2 * size]


def curve(key: str) -> Curve | None:
    bundle = _active.get()
    return bundle.curves.get(key) if bundle else None


def _contract(run: Run) -> str:
    # Freeze the user-controlled work. Runtime settings such as the model, reasoning level
    # and sampler stay visible in comparisons and can differ between paired deployments.
    jobs = []
    if run.protocol != "stability-v1":
        for a in run.attempts:
            jobs.append((a.key, a.fixture, a.cache, a.target, a.cap))
    keys = (
        "timeout_s",
        "concurrency",
        "timing",
        "usage",
        "bridge",
        "tools",
        "limit",
        "padding_k",
        "compact_at",
        "budget_s",
        "grader",
        "sizes_tokens",
        "purpose",
        "pi_output_limit",
    )
    if run.protocol in WIDTH_PROTOCOLS:
        # Width is the treatment. Every other workload keeps its original contract.
        keys = tuple(k for k in keys if k != "concurrency") + ("seed",)
    if run.settings.get("quality_budget"):
        keys += quality_budget.KEYS
    elif "thinking_budget_tokens" in run.settings:
        keys += ("thinking_budget_tokens",)
    from . import stability, workloads

    generators = [inspect.getsource(challenge), inspect.getsource(workloads.marker)]
    if run.protocol in ("stability-v1", "speed-v1", "parallel-speed-v1", "foreground-v1"):
        generators += [inspect.getsource(workloads.speed_request), digest(workloads.TASKS)]
        if run.protocol == "stability-v1":
            generators.append(digest(stability._CYCLE))
    if run.protocol == "agent-probe-v1":
        generators += [inspect.getsource(workloads.probe), inspect.getsource(workloads.tool)]
    return digest([run.protocol, generators, jobs, {k: run.settings.get(k) for k in keys}])


def _path(root: Path, run: Run) -> Path:
    from .history import valid_id

    folder = root / ".local" / "replay"
    path = folder / (valid_id(run.id) + ".json")
    if any(p.is_symlink() for p in (folder.parent, folder, path)):
        raise ReplayError("Refusing linked replay input.")
    return path


def load(root: Path, source: Run) -> Bundle:
    expected = source.evidence.get("input_digest")
    if not expected:
        raise ReplayError("No frozen inputs for this run. Use a fresh run with --parent instead.")
    path = _path(root, source)
    try:
        if not path.is_file() or path.stat().st_size > 2**20:
            raise OSError
        raw = path.read_bytes()
        bundle = Bundle.model_validate_json(raw)
        if raw != bundle.model_dump_json().encode() or digest(bundle.model_dump()) != expected:
            raise ValueError
        return bundle
    except (ValueError, OSError) as exc:
        raise ReplayError("Missing or altered replay bundle. Restore the original copy.") from exc


def _check_treatment(source: Run, name: str) -> None:
    """A deliberate change of harness may reuse inputs. Same-name treatments stay pinned."""
    from . import harness

    if (
        name != "stock"
        and name == source.settings.get("harness")
        and source.settings.get("harness_digest") != harness.fingerprint(name)
    ):
        raise ReplayError(
            "Harness implementation changed or unverified. Restore the pinned version "
            "or start a fresh series."
        )


def _resolve_harness(source: Run, override: str | None, expected: str | None) -> str | None:
    from . import harness, tasks

    suite = source.protocol.removesuffix("-v1")
    if suite not in (
        *tasks.SUITES,
        "task",
        "sessions",
        "journey",
        "parallel-agent",
        "mixed-agent",
        *WIDTH_LIMITS,
    ):
        if override not in (None, "stock") or expected is not None:
            raise ReplayError("Harness controls require a Pi workload.")
        return None

    original = source.settings.get("harness", "stock")
    name = original if override is None else override
    if not isinstance(name, str) or name not in harness.VARIANTS:
        raise ReplayError("Unsupported harness.")
    origin = (
        "explicit"
        if override is not None
        else ("inherited" if "harness" in source.settings else "legacy default")
    )
    typer.echo(f"Pi harness · {name} ({origin})")
    if expected is not None and name != expected:
        raise ReplayError("Resolved harness does not match --expect-harness.")
    _check_treatment(source, name)
    return name


async def prepare(
    root: Path,
    run: Run,
    inputs: str | None,
    http: httpx.AsyncClient,
    profile: Profile,
    *,
    pair_entropy: str | None = None,
):
    """Freeze once before timed dispatch, including tokenizer-dependent filler lengths."""
    from . import history, single

    if run.settings.get("timing") == "pi-json-v1":
        ctx = run.evidence.get("context") or profile.context
        if run.settings.get("quality_budget"):
            quality_budget.check_context(ctx)
        elif type(ctx) is int and (
            run.protocol != "application-v1" or "pi_output_limit" not in run.settings
        ):
            run.settings["pi_output_limit"] = min(16384, ctx // 4)
    contract = _contract(run)
    if inputs:
        if run.parent and run.parent != inputs:
            raise ReplayError("A replay must link to its input source.")
        source = history.read(root, inputs)
        bundle = load(root, source)
        if pair_entropy is not None and bundle.entropy != pair_entropy:
            raise ReplayError("Paired replay inputs changed.")
        name = run.settings.get("harness")
        if isinstance(name, str):
            _check_treatment(source, name)
        if contract != bundle.contract:
            raise ReplayError("Workload, fixture, grading or limits changed. Use a fresh series.")
        run.parent = inputs
    else:
        bundle = Bundle(
            entropy=secrets.token_hex(32) if pair_entropy is None else pair_entropy,
            contract=contract,
        )
        if run.protocol == "context-curve-v1":
            if pair_entropy is not None:
                raise ReplayError("Pair tokenizer-dependent workloads from frozen inputs.")
            with _activate(bundle):
                for a in run.attempts:
                    if a.target and a.cache == "fresh":
                        prefix, calibration = await single.calibrate(
                            http, profile, a.target, key=a.key
                        )
                        bundle.curves[a.key] = Curve.model_validate(
                            {"lines": prefix.count("def transform_"), "calibration": calibration}
                        )
    if run.protocol == "context-curve-v1":
        expected = {a.key: a.target for a in run.attempts if a.target and a.cache == "fresh"}
        if bundle.curves.keys() != expected.keys() or any(
            row.lines > (expected[key] or 0) // 5 for key, row in bundle.curves.items()
        ):
            raise ReplayError("Invalid frozen context sizes.")
        run.settings["curve_calibration"] = "before-timing-v1"
    path = _path(root, run)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    history.atomic(path, bundle.model_dump_json(), create=True)
    run.evidence["input_digest"] = digest(bundle.model_dump())
    return _activate(bundle)


def _options(root: Path, source: Run, bundle: Bundle):
    """Reconstruct the initial plan from the trusted local workload, even on dry run."""
    from . import parallel, repeats, sessions, single, tasks, workloads

    suite = source.protocol.removesuffix("-v1")
    if source.protocol != suite + "-v1" or suite not in {
        *repeats.SUITES,
        "speed",
        "stability",
        *parallel.SUITES,
    }:
        raise ReplayError("Unsupported replay protocol.")
    settings = source.settings
    args = ["run", suite]
    trials = max((a.trial for a in source.attempts), default=1)
    if suite in (*single.SUITES, *tasks.SUITES, "task"):
        if not 1 <= trials <= 20:
            raise ReplayError("Invalid trial count.")
        width = settings.get("concurrency", 1)
        if width != 1:
            if (
                width not in parallel.QUALITY_WIDTHS.get(suite, ())
                or trials != 1
                or not settings.get("quality_budget")
            ):
                raise ReplayError("Invalid quality queue width, trials or policy.")
            args.extend(["--concurrency", str(width)])
    if suite in tasks.SUITES or suite == "task":
        case = source.attempts[0].case if suite == "task" else None
        if case:
            members = [a.case for a in source.attempts if a.trial == 1]
            if len(members) > 1:
                case = tasks.pack_id(members)
            args.append(case)
        if suite == "application" and not settings.get("quality_budget"):
            if settings.get("pi_output_limit") == 32768:
                args.extend(["--pi-app-limit", "32768"])
            if "thinking_budget_tokens" in settings:
                args.extend(["--thinking-budget", str(settings["thinking_budget_tokens"])])
        plan = tasks.select(root, suite, case, trials)
        args.extend(["--trials", str(trials)])
    elif suite in single.SUITES:
        limit = int(str(settings["limit"]))
        sizes = None
        if suite == "context-curve":
            sizes = ",".join(v + "t" for v in str(settings["sizes_tokens"]).split(","))
            args.extend(["--sizes", sizes])
        plan = single.plan(suite, trials, limit, sizes)
        args.extend(["--limit", str(limit), "--trials", str(trials)])
        if (
            suite == "application-single"
            and not settings.get("quality_budget")
            and "thinking_budget_tokens" in settings
        ):
            args.extend(["--thinking-budget", str(settings["thinking_budget_tokens"])])
    elif suite in parallel.SUITES:
        width = int(str(settings["concurrency"]))
        if width not in parallel.WIDTHS:
            raise ReplayError("Invalid concurrency.")
        plan = parallel.plan(root, suite, width, settings.get("seed"))
        args.extend(["--concurrency", str(width)])
    elif suite == "journey":
        from . import journey

        plan = journey.plan(root)
    elif suite == "sessions":
        padding = int(str(settings.get("padding_k", 0)))
        plan = sessions.plan(padding)
        args.extend(["--padding", str(padding)])
        if settings.get("compact_at"):
            args.extend(["--compact-at", str(settings["compact_at"])])
    elif suite == "stability":
        plan = []
        args.extend(["--seconds", str(settings["budget_s"])])
    elif suite == "speed":
        plan = workloads.speed_plan()
    elif suite == "tool-decisions":
        from . import decisions

        plan = decisions.plan()
    elif suite == "agent-probe":
        plan = workloads.probe_plan()
    else:
        raise ReplayError("Unsupported suite for replay.")
    if settings.get("quality_budget"):
        expected = quality_budget.settings(
            agent=settings.get("timing") == "pi-json-v1",
            thinking=settings.get("reasoning") != "off",
        )
        if any(settings.get(k) != v for k, v in expected.items()):
            raise ReplayError("Quality budgets changed.")
        quality_budget.configure_probes(suite, plan)
        args.append("--unified")
    else:
        args.append("--original")
    if _contract(source.model_copy(update={"attempts": plan})) != bundle.contract:
        raise ReplayError("Source inputs no longer match current suite. Restore pinned fixtures.")
    if suite in repeats.SUITES:
        if settings.get("seed") is None:
            args.append("--unseeded")
        else:
            args.extend(["--seed", str(settings["seed"])])
    if settings.get("purpose") == "validation":
        args.append("--smoke")
    args.extend(["--timeout", str(settings["timeout_s"]), "--inputs", source.id])
    return args


def command(
    ctx: typer.Context,
    source: str,
    profile: Annotated[str | None, typer.Option("-p", "--profile")] = None,
    runner: str = "local",
    target: str | None = None,
    harness: str | None = None,
    expect_harness: Annotated[
        str | None, typer.Option(help="Require this resolved Pi harness before dispatch.")
    ] = None,
    change: str = "replay",
    dry_run: bool = False,
    telemetry: bool = False,
    server_spec: Path | None = None,
    evidence: Path | None = None,
):
    """Replay frozen benchmark inputs at an explicit destination or parse an SSE recording."""
    from . import cli, config, history, recording

    if source.endswith(".json") or "/" in source:
        if harness is not None or expect_harness is not None:
            cli.fail("Harness controls require a Pi workload.")
        try:
            typer.echo(json.dumps(asyncio.run(recording.replay(Path(source)))))
            return
        except (ValueError, TypeError, KeyError, OSError):
            cli.fail("Recording unreadable or parser behavior changed.")
    try:
        old = history.read(ctx.obj, source)
        bundle = load(ctx.obj, old)
        args = _options(ctx.obj, old, bundle)
        resolved = _resolve_harness(old, harness, expect_harness)
        if profile:
            _, candidate = config.load_profile(ctx.obj, profile, None, None)
            if "--seed" in args:
                candidate.sampling["seed"] = int(args[args.index("--seed") + 1])
            elif "--unseeded" in args:
                candidate.sampling.pop("seed", None)
            changed = {"engine": candidate.engine, "model": candidate.model}
            changed.update(
                config.settings(
                    candidate,
                    old.settings.get("sampling") == "greedy",
                    float(str(old.settings["timeout_s"])),
                )
            )
            if resolved is not None:
                changed["harness"] = resolved
            if "adapter" in old.settings or candidate.adapter != "off":
                changed["adapter"] = candidate.adapter
            changed["concurrency"] = old.settings.get("concurrency", 1)
            if old.settings.get("quality_budget") and (candidate.reasoning == "off") != (
                old.settings.get("reasoning") == "off"
            ):
                raise ReplayError(
                    "Replay requires the same thinking allowance. Start a fresh series."
                )
            before = {**old.settings, "engine": old.engine, "model": old.model}
            before.setdefault("harness", "stock")
            keys = sorted(k for k in changed if k != "seed" and before.get(k) != changed[k])
            typer.echo("Declared changes: " + (", ".join(keys) or "none detected"))
        typer.echo(
            f"Verified recipe {old.evidence['input_digest']} · {old.protocol} · {len(old.attempts)} source attempts"
        )
        typer.echo(
            "Replay controls task inputs only. Verify actual requests, cache and launch evidence."
        )
        if dry_run:
            return
        if not profile:
            cli.fail("Choose a destination with --profile.")
        else:
            args.extend(["--profile", profile, "--runner", runner, "--change", change])
        for option, value in (
            ("--target", target),
            ("--harness", resolved),
            ("--server-spec", server_spec),
            ("--evidence", evidence),
        ):
            if value is not None:
                args.extend([option, str(value)])
        if telemetry or (old.settings.get("telemetry") and not candidate.openrouter):
            args.append("--telemetry")
    except ReplayError as exc:
        cli.fail(str(exc))
        return
    except (ValueError, TypeError, IndexError, KeyError, OSError):
        cli.fail("Invalid or missing replay source, fixture or destination.")
        return

    # Go through the ordinary parsed run command, including target and runner safeguards.
    code = typer.main.get_command(cli.app).main(
        args=["--root", str(ctx.obj), *args],
        standalone_mode=False,
    )
    if code:
        raise typer.Exit(code)
