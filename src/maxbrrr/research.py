"""Reviewed model behavior and per-launch checks, outside the measurement clock."""

import hashlib
import json
import math
import tomllib
from pathlib import Path

import typer
from pydantic import Field

from . import config, workloads
from .domain import WIDTH_LIMITS, Label, Record, Run, digest

app = typer.Typer(no_args_is_help=True)


class Review(Record):
    version: int = Field(ge=1, le=1)
    model: Label
    engine: Label
    build: Label
    weights: Label
    template_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    sources: list[str] = Field(min_length=2)
    modes: dict[Label, Label] = Field(min_length=1)
    behavior: str = Field(min_length=20)
    limitations: str = Field(min_length=10)
    sampling: dict[str, float]
    thinking_budget: int | None = Field(default=None, gt=0)
    probe_thinking_budget: int | None = Field(default=None, gt=0)
    adapter: Label = "off"
    adapter_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


def read(root: Path, p: config.Profile):
    if not p.review:
        raise ValueError("review required")
    f = root / "research" / (p.review + ".toml")
    if f.is_symlink():
        raise ValueError("invalid review")
    review = Review.model_validate(tomllib.loads(f.read_text()))
    if (p.model, p.engine, p.build, p.weights, p.adapter) != (
        review.model,
        review.engine,
        review.build,
        review.weights,
        review.adapter,
    ):
        raise ValueError("review identity changed")
    if (p.adapter == "off") != (review.adapter_sha256 is None):
        raise ValueError("unverified adapter")
    if p.reasoning not in review.modes:
        raise ValueError("unsupported effort")
    if {k: v for k, v in p.sampling.items() if k != "seed"} != review.sampling:
        raise ValueError("sampling differs from reviewed recipe")
    return review


def distinct_levels(modes: dict[str, str]) -> list[str]:
    """Prefer a native request over any aliases targeting that same behavior."""
    choices = {}
    for requested in ("off", "low", "medium", "high", "xhigh"):
        resolved = modes.get(requested)
        if resolved and (resolved not in choices or requested == resolved):
            choices[resolved] = requested
    return list(choices.values())


@app.command()
def check(ctx: typer.Context, profile: str = typer.Option(..., "--profile", "-p")):
    """Check a pinned research record and profile without contacting a server."""
    try:
        _, p = config.load_profile(ctx.obj, profile, None, None)
        rev = read(ctx.obj, p)
    except (ValueError, OSError, KeyError):
        typer.echo("Missing, invalid or mismatched model review.")
        raise typer.Exit(2) from None
    typer.echo(f"{profile} · {p.reasoning} → {rev.modes[p.reasoning]} · {digest(rev.model_dump())}")
    typer.echo("Distinct requests · " + ", ".join(distinct_levels(rev.modes)))
    aliases = [f"{k} → {v}" for k, v in rev.modes.items() if k != v]
    if aliases:
        typer.echo("Aliases · " + ", ".join(aliases))
    typer.echo(f"Reviewed per-reply allowance · {rev.thinking_budget or 'check at launch'}")
    if rev.probe_thinking_budget:
        typer.echo(f"2,048-token tool probe allowance · {rev.probe_thinking_budget}")
    typer.echo(rev.behavior)
    typer.echo(rev.limitations)
    for source in rev.sources:
        typer.echo(source)


def launch_evidence(
    path: Path,
    p: config.Profile,
    review: Review,
    observed: dict,
    mode: str,
    *,
    suite: str | None = None,
    unified: bool = False,
):
    """Require the same verified snapshot as config.attest, plus explicit launch facts."""
    file = tomllib.loads(path.read_text())
    raw = (path.parent / file["source"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != observed.get("operator_source"):
        raise ValueError("runtime evidence changed")
    data = json.loads(raw)
    expected_budget = review.thinking_budget
    if unified:
        # Keep the reviewed launch constant. Historical reasoning caps can depend on
        # reply size even within one deployment, e.g. 6,144 on 8K standalone repairs.
        prior = data.get("previous_thinking_budgets", {})
        if not isinstance(prior, dict) or any(type(n) is not int or n <= 0 for n in prior.values()):
            raise ValueError("incomplete launch evidence")
        if suite in prior:
            observed["previous_reasoning_limit"] = prior[suite]
        elif suite in ("agent-probe", "tool-decisions"):
            observed["previous_reasoning_limit"] = review.probe_thinking_budget
    elif suite in ("agent-probe", "tool-decisions") and review.probe_thinking_budget is not None:
        expected_budget = review.probe_thinking_budget
    for k in config.CRITICAL:
        if observed.get("operator_" + k) is None:
            raise ValueError("incomplete launch evidence")
    request_only = (
        unified
        and suite in WIDTH_LIMITS
        and expected_budget is None
        and data.get("thinking_budget_source") == "request-only"
        and "thinking_budget" not in data
    )
    if (
        data.get("template_sha256") != review.template_sha256
        or (
            not request_only
            and (type(data.get("thinking_budget")) is not int or data["thinking_budget"] <= 0)
        )
        or (expected_budget is not None and data["thinking_budget"] != expected_budget)
        or data.get("adapter") != review.adapter
        or data.get("reasoning") != review.modes.get(mode)
    ):
        raise ValueError("launch does not match review")
    recipe = data.get("recipe")
    if not isinstance(recipe, dict) or not recipe:
        raise ValueError("incomplete launch evidence")
    if p.engine == "infernix":
        for key in ("host_cache_mib", "ngram_cache_mib", "slots", "kv_capacity"):
            if type(recipe.get(key)) is not int or recipe[key] < (
                1 if key in ("slots", "kv_capacity") else 0
            ):
                raise ValueError("incomplete launch evidence")
        for key in ("kv_format", "ngram_residency", "draft_revision", "artifact_manifest"):
            if (
                not isinstance(recipe.get(key), str)
                or not recipe[key]
                or config.safe_alias(recipe[key]) != recipe[key]
            ):
                raise ValueError("incomplete launch evidence")
        for key in (
            "host_cache_mib",
            "ngram_cache_mib",
            "slots",
            "kv_capacity",
            "kv_format",
            "ngram_residency",
            "draft_revision",
            "artifact_manifest",
        ):
            observed["recipe_" + key] = recipe[key]
    if "dry_multiplier" in recipe or "baseline_dry_multiplier" in data:
        dry = recipe.get("dry_multiplier")
        baseline = data.get("baseline_dry_multiplier", dry)
        if any(
            type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in (dry, baseline)
        ):
            raise ValueError("incomplete launch evidence")
        observed["recipe_dry_multiplier"] = dry
        if dry != baseline:
            reason = data.get("dry_change_reason")
            if reason not in ("exact-copy-regression", "matched-control", "operator-experiment"):
                raise ValueError("incomplete launch evidence")
            observed.update(baseline_dry_multiplier=baseline, dry_change_reason=reason)
    observed["recipe_digest"] = digest(recipe)
    launch = data.get("launch_id")
    if not isinstance(launch, str) or not launch or config.safe_alias(launch) != launch:
        raise ValueError("missing launch identity")
    observed.update(launch_id=launch, adapter=review.adapter)
    if request_only:
        observed["thinking_budget_source"] = "request-only"
    else:
        observed["thinking_budget"] = data["thinking_budget"]
    if review.adapter != "off" and (
        data.get("adapter_sha256") != review.adapter_sha256
        or data.get("adapter_active") is not True
        or data.get("all_targets_loaded") is not True
    ):
        raise ValueError("unverified adapter")
    if review.adapter_sha256:
        observed["adapter_sha256"] = review.adapter_sha256


async def preflight(http, p, observed):
    """One exact synthetic read, write and recall per session. Never touch the user's files."""
    if observed.get("model") != config.safe_alias(p.model):
        raise ValueError("model mismatch")
    probe = Run(
        profile="preflight",
        engine=p.engine,
        model=config.safe_alias(p.model),
        protocol="preflight-v1",
        evaluator="preflight",
        settings={},
        attempts=workloads.probe_plan(),
    )
    await workloads.probe(probe, http, p, 90, lambda: None)
    observed["probe_passes"] = sum(a.status == "pass" for a in probe.attempts)
    observed["probe_results"] = ", ".join(f"{a.case} {a.error or a.status}" for a in probe.attempts)
    misses = []
    for a in probe.attempts:
        if a.error == "invalid_response":
            shape = a.outcomes.get("probe_shape_v1", "unknown")
            reason = "wrong_value" if shape in ("one_string", "text") else shape
            misses.append(f"{a.case} {reason}")
    if misses:
        observed["probe_misses_v1"] = ", ".join(misses)
    blocked = probe.conflicts or any(
        a.error == "session_leak" or (a.status == "error" and a.error != "missing_prerequisite")
        for a in probe.attempts
    )
    observed["preflight"] = (
        "blocked" if blocked else ("verified" if observed.get("launch_id") else "unattested")
    )
