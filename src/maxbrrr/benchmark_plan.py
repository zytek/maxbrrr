"""Generate staged benchmark jobs offline. No endpoint, credentials or archive required."""

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

import typer

from . import hard, parallel, quality_budget

# Keep three serial draws for the full suite. The paired width pilot showed
# repeat losses under load, so loaded repetitions form a separate sample.
HYBRID_CONTROLS = {
    suite: (101, 102, 103) if suite == "full" else (101,) for suite in parallel.FLEXIBLE
}
STAGES = ("triage", "qualification", "recommended", "extended", "baseline")
PROBES = ("agent-probe", "tool-decisions", "sessions")
CORE = (*PROBES, "single-repair-quick", "expansion", "full", "journey")
APPS = ("application-single", "application")
DIRECT = ("agent-probe", "tool-decisions", "single-repair-quick", "application-single")
ATTEMPTS = {
    "agent-probe": 6,
    "tool-decisions": 8,
    "sessions": 5,
    "single-repair-quick": 4,
    "expansion": 6,
    "full": 16,
    "journey": 4,
    "repository-hard": 12,
    "application": 6,
    "application-single": 6,
    "mixed-agent": 16,
}
# Preserve the original rotation within each stage. Never repeat a promoted job.
ORDER = {
    101: ("low", "xhigh", "high"),
    102: ("high", "low", "xhigh"),
    103: ("xhigh", "high", "low"),
    104: ("low", "high", "xhigh"),
    105: ("xhigh", "low", "high"),
}


@dataclass(frozen=True)
class Job:
    suite: str
    seed: int
    effort: str
    concurrency: int = 1
    original: bool = False

    def queue_row(self):
        return [self.suite, self.concurrency, self.seed, self.effort]

    def specification(self):
        agent = self.suite not in DIRECT
        spec = {
            "suite": self.suite,
            "seed": self.seed,
            "effort": self.effort,
            "concurrency": self.concurrency,
            "attempts": ATTEMPTS[self.suite],
            "required_grader": "application-v2" if self.suite in APPS else None,
        }
        if self.suite == "repository-hard":
            spec["required_grader"] = "repository-hard-v1" if self.original else hard.VERSION
        if self.original:
            old = quality_budget.previous(self.suite, agent)
            return {
                **spec,
                "timeout_s": old["time"],
                "max_tokens_per_reply": old["output"],
                "pi_request_limit": old.get("requests"),
            }
        return {
            **spec,
            "pi_request_limit": None,
            **quality_budget.settings(agent=agent),
            "max_tokens_per_reply": quality_budget.OUTPUT,
            "reason": "Use the same allowances across efforts and deployments. Report usage beyond staged-v1 limits.",
        }


def first_stage(job):
    if job.suite in CORE:
        if job.seed <= 103 and (
            job.effort == "high"
            or (job.suite in PROBES and job.seed == 101)
            or (job.suite == "journey" and job.effort == "xhigh")
        ):
            return "triage"
        if job.suite == "full" and job.seed == 101:
            return "qualification"
        return "recommended"
    if job.suite == "application":
        return "qualification" if job.seed == 101 else "recommended"
    if job.suite == "application-single":
        return "recommended"
    if job.suite == "repository-hard":
        if job.seed == 101 and job.effort == "high":
            return "qualification"
        if job.effort == "xhigh" and job.seed != 101:
            return "extended"
        return "recommended"
    raise ValueError(f"Unknown serial suite {job.suite}")


def campaign_jobs(original):
    for seed, order in ORDER.items():
        for suite in CORE:
            for effort in order:
                yield Job(suite, seed, effort, original=original)
        if seed <= 103:
            yield Job("application-single", seed, "high", original=original)
            yield Job("application", seed, "xhigh", original=original)
            for effort in order:
                yield Job("repository-hard", seed, effort, 1 if original else 2, original)


def _planned(stage, after=None, *, original=False):
    if stage == "load":
        if after is not None:
            raise ValueError("load is independent of campaign stages")
        return [
            Job("mixed-agent", 101, effort, c, original) for c in (2, 4) for effort in ORDER[101]
        ]
    start = STAGES.index(after) + 1 if after else 0
    stop = STAGES.index(stage) + 1
    if start >= stop:
        raise ValueError("--after must precede the requested stage")
    if stage == "baseline":
        if original:
            raise ValueError("The paired Qwen4 baseline requires quality-v1.")
        # Additional coverage for the local reference. Preserve every earlier stage as a prefix.
        jobs = _planned("extended")
        selected = set(jobs)
        for seed in range(101, 104):
            for suite in APPS:
                for effort in ORDER[seed]:
                    extra = Job(suite, seed, effort)
                    if extra not in selected:
                        jobs.append(extra)
        jobs.append(Job("repository-hard", 101, "high", 1))
        jobs.extend(_planned("load"))
        return jobs[len(_planned(after)) :] if after else jobs
    return [
        job
        for part in STAGES[start:stop]
        for job in campaign_jobs(original)
        if first_stage(job) == part
    ]


def schedule(strategy, workers=None, overrides=()):
    """Freeze a policy before dispatch. Never infer widths from the latest result."""
    if strategy not in ("planned", "serial", "hybrid", "parallel"):
        raise ValueError("Unknown scheduling strategy.")
    if workers is not None and (strategy != "parallel" or workers not in (2, 3, 4)):
        raise ValueError("--workers requires --strategy parallel and width 2, 3 or 4.")
    if overrides and strategy != "hybrid":
        raise ValueError("--suite-width requires --strategy hybrid.")
    if strategy == "parallel":
        return {name: workers or 2 for name in parallel.FLEXIBLE}
    widths = dict.fromkeys(parallel.FLEXIBLE, 1)
    if strategy == "hybrid":
        widths["full"] = 2
    seen = set()
    for entry in overrides or ():
        name, _, raw = entry.partition("=")
        if name not in widths or name in seen or raw not in ("1", "2", "3", "4"):
            raise ValueError(
                "Specify each of full, expansion, application or application-single once as SUITE=1..4."
            )
        widths[name] = int(raw)
        seen.add(name)
    return widths


def plan(
    stage="qualification",
    after=None,
    *,
    original=False,
    strategy="planned",
    workers=None,
    overrides=(),
):
    jobs = _planned(stage, after, original=original)
    widths = schedule(strategy, workers, overrides)
    if strategy == "planned":
        return jobs
    if original or stage == "load":
        raise ValueError("Historical and dedicated load plans have fixed widths.")
    selected = []
    for job in jobs:
        # The load probes always measure the two prescribed widths. In forced modes
        # the extra C1 hard control would duplicate or contradict the chosen arm.
        if job.suite == "repository-hard" and strategy in ("serial", "parallel"):
            if job.concurrency == 1:
                continue
            if strategy == "serial":
                job = replace(job, concurrency=1)
        if job.suite in widths and not (
            strategy == "hybrid" and job.seed in HYBRID_CONTROLS[job.suite]
        ):
            job = replace(job, concurrency=widths[job.suite])
        selected.append(job)
    return selected


def check_results(jobs, paths, *, by_suite=None, split_width=False):
    """Check coverage of explicit, schema-validated records. Never select by latest run."""
    missing = {tuple(j.queue_row()): j for j in jobs}
    seen = set()
    deployment = None
    inputs = {}
    seconds = 0.0
    for path in paths:
        run = json.loads(path.read_text())
        settings, evidence = run["settings"], run["evidence"]
        suite = run["protocol"].removesuffix("-v1")
        key = (suite, settings["concurrency"], settings["seed"], settings["reasoning"])
        if key not in missing or run["id"] in seen or run["protocol"] != suite + "-v1":
            raise ValueError(f"{path.name} is duplicate or outside the plan")
        seen.add(run["id"])
        job = missing.pop(key)
        spec = job.specification()
        attempts = run["attempts"]
        if (
            run["interrupted"]
            or not run["ended"]
            or run["conflicts"]
            or settings.get("purpose") == "validation"
            or not math.isfinite(run["duration_s"])
            or run["duration_s"] < 0
            or not settings.get("seed_override")
            or settings.get("pi_request_limit", spec["pi_request_limit"])
            != spec["pi_request_limit"]
            or (job.concurrency > 1 and evidence.get("client_peak") != job.concurrency)
            or settings["timeout_s"] != spec["timeout_s"]
            or len(attempts) != spec["attempts"]
            or len({a["case"] for a in attempts}) != len(attempts)
            or any(a["status"] not in ("pass", "fail", "error") for a in attempts)
        ):
            raise ValueError(f"{path.name} has incomplete work, conflicts or incompatible settings")
        cap_setting = "limit" if suite in DIRECT else "pi_output_limit"
        if settings.get(cap_setting, spec["max_tokens_per_reply"]) != spec["max_tokens_per_reply"]:
            raise ValueError(f"{path.name} has a different configured output cap")
        if settings.get("quality_budget") != spec.get("quality_budget"):
            raise ValueError(f"{path.name} has a different quality policy")
        if "quality_budget" in spec and any(
            settings.get(k) != v
            for k, v in quality_budget.settings(agent=suite not in DIRECT).items()
        ):
            raise ValueError(f"{path.name} has different quality budgets")
        if spec["required_grader"] and settings.get("grader") != spec["required_grader"]:
            raise ValueError(f"{path.name} has a different grader")
        for a in attempts:
            if (
                a["cap"] is None
                and a["status"] == "error"
                and a.get("error") == "missing_prerequisite"
            ):
                continue
            if a["cap"] != spec["max_tokens_per_reply"]:
                raise ValueError(f"{path.name} has a different output cap")
        if not job.original:
            quality_budget.require_dry_off(
                run.get("engine", ""), run["model"], evidence.get("recipe_dry_multiplier")
            )
        recipe = evidence.get("recipe_digest")
        provider = settings.get("provider_tag")
        identity = (
            run["model"],
            settings.get("target"),
            settings.get("remote_model"),
            settings.get("weights"),
            settings.get("build"),
            recipe,
            provider,
        )
        if not (recipe or provider) or (deployment is not None and deployment != identity):
            raise ValueError(f"{path.name} has a missing or different deployment")
        deployment = identity
        key = (suite, job.seed, job.concurrency, spec["max_tokens_per_reply"])
        digest = evidence.get("input_digest")
        if not digest or inputs.setdefault(key, digest) != digest:
            raise ValueError(f"{path.name} has missing or mismatched replay inputs")
        seconds += run["duration_s"]
        if by_suite is not None and not job.original:
            row = by_suite.setdefault(
                f"{suite}/C{job.concurrency}" if split_width else suite,
                {
                    "attempts": 0,
                    "passed": 0,
                    "passed_in_time": 0,
                    "within": 0,
                    "exceeded": 0,
                    "unknown": 0,
                    "seconds": 0.0,
                },
            )
            row["seconds"] += run["duration_s"]
            row["attempts"] += len(attempts)
            for a in attempts:
                if a["status"] == "pass":
                    metrics = a.get("metrics", {})
                    row["passed"] += 1
                    row["passed_in_time"] += metrics.get("previous_time_exceeded") == 0
                    flag = metrics.get("previous_limits_exceeded")
                    row[{0: "within", 1: "exceeded"}.get(flag, "unknown")] += 1
    if missing:
        raise ValueError(f"Missing {len(missing)} planned runs")
    return seconds


def command(
    stage: Literal[
        "triage", "qualification", "recommended", "extended", "baseline", "load"
    ] = "qualification",
    after: str | None = typer.Option(None, help="Omit a completed stage and its predecessors."),
    original: bool = typer.Option(
        False, "--original", help="Use the historical staged-v1 C1 selection."
    ),
    strategy: Literal["planned", "serial", "hybrid", "parallel"] = typer.Option(
        "planned", help="Schedule independent cases. Dedicated load probes stay fixed."
    ),
    workers: int | None = typer.Option(
        None, help="Forced parallel width (2, 3 or 4). Hard repositories cap at 2."
    ),
    suite_width: list[str] | None = typer.Option(
        None,
        "--suite-width",
        help="Hybrid override after serial controls (101–103 for full, 101 elsewhere). Repeat SUITE=WIDTH for full, expansion, application or application-single.",
    ),
    output: Literal["manifest", "queue"] = typer.Option("manifest", "--format"),
    check: list[Path] | None = typer.Argument(
        None, help="Explicit selected result paths to check instead of emitting a plan."
    ),
):
    """Plan a staged campaign offline, or check a complete selection of archived jobs."""
    try:
        if after is not None and after not in STAGES:
            raise ValueError("Choose a preceding campaign stage.")
        jobs = plan(
            stage,
            after,
            original=original,
            strategy=strategy,
            workers=workers,
            overrides=suite_width,
        )
        metadata = (
            {}
            if strategy == "planned"
            else {
                "strategy": strategy,
                "suite_widths": schedule(strategy, workers, suite_width),
                "serial_control_seeds": HYBRID_CONTROLS if strategy == "hybrid" else {},
                "hard_widths": sorted(
                    {j.concurrency for j in jobs if j.suite == "repository-hard"}
                ),
                "load_widths": [2, 4] if stage == "baseline" else [],
            }
        )
        if check:
            if output == "queue":
                raise ValueError("A result check cannot emit a queue.")
            by_suite = {}
            seconds = check_results(
                jobs,
                check,
                by_suite=by_suite,
                split_width=bool(metadata) or stage in ("baseline", "load"),
            )
            summary = {**metadata, "runs": len(jobs), "measured_hours": round(seconds / 3600, 3)}
            if by_suite:
                summary["previous_limits_by_suite"] = by_suite
            typer.echo(json.dumps(summary))
            return
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from None
    if output == "queue":
        typer.echo(json.dumps([job.queue_row() for job in jobs]))
        return
    typer.echo(
        json.dumps(
            {
                "version": "staged-v4" if metadata else "staged-v1" if original else "staged-v3",
                **metadata,
                "stage": stage,
                "after": after,
                "runs": len(jobs),
                "attempts": sum(ATTEMPTS[j.suite] for j in jobs),
                "jobs": [job.specification() for job in jobs],
            },
            indent=2,
        )
    )
