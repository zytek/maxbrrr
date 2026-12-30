"""Plan matched endpoint loads and audit explicit runs without opening private histories."""

import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from itertools import permutations
from pathlib import Path
from typing import Literal

import typer

from . import history, inventory, parallel, quality_budget
from .domain import WIDTH_LIMITS, WIDTH_PROTOCOLS, Attempt, Run, digest

app = typer.Typer(no_args_is_help=True)
Series = dict[tuple[int, int], list[Run]]


def schedule(suite: str, first: int, count: int):
    if suite not in WIDTH_LIMITS or not 1 <= count <= 100 or not 0 <= first <= 2**31 - count:
        raise ValueError("Check suite, first seed and count.")
    orders = list(permutations(WIDTH_LIMITS[suite]))
    # Rotate the leading width before reversing the direction of the rotation.
    if len(orders) == 6:
        orders = [orders[i] for i in (0, 3, 4, 1, 2, 5)]
    for i, seed in enumerate(range(first, first + count)):
        order = orders[i % len(orders)]
        cases = parallel.panel_cases(suite, seed)
        for block, w in enumerate(order + order[::-1], 1):
            yield {
                "suite": suite,
                "seed": seed,
                "block": block,
                "concurrency": w,
                "inputs_from_block": None if block == 1 else 1,
                "groups": [cases[j : j + w] for j in range(0, len(cases), w)],
            }


@app.command()
def plan(
    suite: Literal[
        "width-study", "width-panel", "width-holdout", "width-repository", "width-app"
    ] = "width-panel",
    first_seed: int = 401,
    count: int = 6,
):
    """Print a counterbalanced JSON plan. Each seed reuses the first run's private inputs."""
    try:
        blocks = list(schedule(suite, first_seed, count))
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({"version": "width-plan-v1", "blocks": blocks}, indent=2))


def _integer(run: Run, key: str) -> int:
    value = run.settings.get(key)
    if type(value) is not int:
        raise ValueError(f"{run.id} lacks an integer {key}")
    return value


def _identity(run: Run):
    settings = {k: v for k, v in run.settings.items() if k not in ("concurrency", "seed")}
    machine = [run.machine.get("host_id"), inventory.dimensions(run.machine)]
    # Retain observed runtime and launch controls, including absence and provenance
    # of a thinking cap. Inputs, probes and review timestamps vary per block.
    evidence = {
        key: value
        for key, value in run.evidence.items()
        if key not in {"operator_source", "operator_captured_at", "input_digest", "client_peak"}
        and not key.startswith("probe_")
    }
    if (
        not all(evidence.get(k) for k in ("launch_id", "review_digest", "recipe_digest"))
        or not settings.get("snapshot")
        or not run.evaluator
    ):
        raise ValueError(f"{run.id} lacks deployment evidence")
    if settings.get("purpose") == "validation" or evidence.get("preflight") != "verified":
        raise ValueError(f"{run.id} requires a scored run with verified preflight")
    return digest(
        [
            run.protocol,
            run.profile,
            run.engine,
            run.model,
            run.evaluator,
            settings,
            machine,
            evidence,
        ]
    )


def _series(runs: list[Run]) -> Series:
    if not runs or len({r.id for r in runs}) != len(runs):
        raise ValueError("Supply distinct run IDs for one deployment.")
    if any(
        r.protocol not in WIDTH_PROTOCOLS
        or r.settings.get("quality_budget") != quality_budget.VERSION
        for r in runs
    ):
        raise ValueError("Use only matched quality-v1 width diagnostics.")
    if len({_identity(r) for r in runs}) != 1:
        raise ValueError("Separate deployments, protocols, builds, launches or settings.")
    groups: Series = defaultdict(list)
    inputs = {}
    fixtures = {}
    first = {}
    for r in runs:
        seed = _integer(r, "seed")
        w = _integer(r, "concurrency")
        suite = r.protocol.removesuffix("-v1")
        required = {"width-app": "application-v2", "width-repository": "repository-v1"}.get(suite)
        if required and r.settings.get("grader") != required:
            raise ValueError(f"{r.id} requires the {required} grader")
        if w not in WIDTH_LIMITS[suite] or [a.case for a in r.attempts] != parallel.panel_cases(
            suite, seed
        ):
            raise ValueError(f"{r.id} has an unexpected width or case order")
        if any(a.trial != 1 for a in r.attempts):
            raise ValueError("Unexpected trial index.")
        key = r.evidence.get("input_digest")
        if not key or key != inputs.setdefault(seed, key):
            raise ValueError(f"Missing or different frozen inputs at seed {seed}")
        for a in r.attempts:
            if not a.fixture or fixtures.setdefault(a.case, a.fixture) != a.fixture:
                raise ValueError(f"Missing or changed fixture {a.case}")
            h = a.outcomes.get("initial_request_hash")
            if h and (
                not re.fullmatch("[0-9a-f]{64}", h) or h != first.setdefault((seed, a.case), h)
            ):
                raise ValueError(f"Different initial requests at seed {seed} for {a.case}")
        groups[seed, w].append(r)
    for (seed, w), rs in groups.items():
        if len(rs) > 2:
            raise ValueError(f"Select at most two runs for seed {seed} at C{w}.")
        rs.sort(key=lambda r: datetime.fromisoformat(r.created))
    return groups


def _exclusions(r: Run) -> list[str]:
    reasons = [*r.conflicts, *history.incidents(r)]
    if r.interrupted or not r.ended:
        reasons.append("incomplete")
    if r.evidence.get("client_peak") != r.settings["concurrency"]:
        reasons.append("unverified_width")
    return reasons


def _individual(a: Attempt) -> str:
    if (
        not a.outcomes.get("initial_request_hash")
        or not a.metrics.get("requests")
        or a.status not in ("pass", "fail")
        or a.error == "session_leak"
        or {"over_cap", "unconfirmed_load"}.intersection(a.flags)
    ):
        return "unresolved"
    return a.status


def _grade(r: Run, a: Attempt) -> str:
    return "unresolved" if _exclusions(r) else _individual(a)


def _timing_exclusions(r: Run) -> list[str]:
    reasons = _exclusions(r)
    if not r.duration_s or not math.isfinite(r.duration_s) or r.duration_s <= 0:
        reasons.append("invalid_duration")
    if any(_individual(a) == "unresolved" for a in r.attempts):
        reasons.append("unresolved_attempt")
    if not reasons and not parallel.valid_queue(r):
        reasons.append("invalid_queue")
    return reasons


def _timed(r: Run) -> bool:
    return not _timing_exclusions(r)


def _change(x: str, y: str) -> str:
    if "unresolved" in (x, y):
        return "unresolved"
    if x == y:
        return "both_" + x
    return "gain" if y == "pass" else "loss"


def _counts(pairs):
    c = Counter(pairs)
    return {k: c[k] for k in ("gain", "loss", "both_pass", "both_fail", "unresolved")}


def _retry_cost(first: Run, second: Run, width: int) -> float | None:
    # Preserve complete groups and charge a successful neighbour again if necessary.
    spans = []
    for i in range(0, len(second.attempts), width):
        wall = [a.metrics.get("validated_s") for a in second.attempts[i : i + width]]
        if any(v is None or not math.isfinite(v) or v <= 0 for v in wall):
            return None
        spans.append(max(v for v in wall if v is not None))
    total = sum(spans)
    if not second.duration_s or abs(total - second.duration_s) > max(1.0, 0.02 * second.duration_s):
        return None
    return (
        sum(
            t
            for i, t in enumerate(spans)
            if any(a.status == "fail" for a in first.attempts[i * width : (i + 1) * width])
        )
        * second.duration_s
        / total
    )


def _retries(groups: Series, seeds: list[int], start: int, retry: int):
    result = []
    for i in (0, 1):
        kept = rescued = attempts = 0
        first_wall = extra = 0.0
        for seed in seeds:
            a, b = groups[seed, start][i], groups[seed, retry][1 - i]
            cost = _retry_cost(a, b, retry)
            if cost is None:
                return None
            first_wall += a.duration_s or 0
            extra += cost
            for x, y in zip(a.attempts, b.attempts, strict=True):
                attempts += 1
                kept += x.status == "pass"
                rescued += x.status == "fail" and y.status == "pass"
        result.append(
            {
                "initial_repeat": i + 1,
                "cases": attempts,
                "first_pass": kept,
                "recovered": rescued,
                "retained": kept + rescued,
                "first_s": first_wall,
                "extra_s": extra,
                "total_s": first_wall + extra,
            }
        )
    return result if seeds else None


def _delta(groups: list[dict[str, int]]) -> float | None:
    n = sum(sum(c.values()) - c["unresolved"] for c in groups)
    return 100 * sum(c["gain"] - c["loss"] for c in groups) / n if n else None


def _sensitivity(groups):
    counts = {key: _counts(values) for key, values in groups.items()}
    return [
        {
            "omitted": key,
            "delta_pp": _delta([c for other, c in counts.items() if other != key]),
        }
        for key in counts
    ]


def _latency(queues: list[Run]):
    times = [a.metrics.get("validated_s") for r in queues for a in r.attempts]
    available = sorted(x for x in times if x is not None and math.isfinite(x) and x > 0)
    return {
        "observed": len(available),
        "missing": len(times) - len(available),
        "p50_s": available[math.ceil(0.50 * len(available)) - 1] if available else None,
        "p95_s": available[math.ceil(0.95 * len(available)) - 1] if available else None,
    }


def _comparison(groups: Series, seeds: list[int], w: int, reference: Series | None = None):
    by_case = defaultdict(list)
    by_seed = defaultdict(list)
    switches = []
    timed = []
    for seed in seeds:
        left = groups.get((seed, 1), []) if reference is None else reference.get((seed, w), [])
        right = groups.get((seed, w), [])
        # Missing blocks cannot be aligned to a repeat by position alone.
        if len(left) != 2 or len(right) != 2:
            continue
        for a, b in zip(left, right, strict=True):
            if _timed(a) and _timed(b):
                timed.append((a, b))
        for i, attempt in enumerate(left[0].attempts):
            outcomes = [
                _change(_grade(a, a.attempts[i]), _grade(b, b.attempts[i]))
                for a, b in zip(left, right, strict=True)
            ]
            by_case[attempt.case].extend(outcomes)
            by_seed[seed].extend(outcomes)
            if outcomes[0] == outcomes[1] and outcomes[0] in ("gain", "loss"):
                switches.append({"seed": seed, "case": attempt.case, "change": outcomes[0]})
    quality = _counts(v for case in by_case.values() for v in case)
    n = sum(quality.values()) - quality["unresolved"]
    timing = None
    if timed:

        def totals(index):
            wall = sum(t[index].duration_s or 0 for t in timed)
            passes = sum(a.status == "pass" for t in timed for a in t[index].attempts)
            output = [a.metrics.get("output_tokens") for t in timed for a in t[index].attempts]
            return {
                "wall_s": wall,
                "passes": passes,
                "attempt_latency": _latency([t[index] for t in timed]),
                "passes_per_hour": 3600 * passes / wall,
                "aggregate_output_tps": None
                if None in output
                else sum(v for v in output if v is not None) / wall,
            }

        a, b = totals(0), totals(1)
        timed_seeds = sorted({_integer(x, "seed") for x, y in timed})
        timing = {
            "queue_pairs": [[x.id, y.id] for x, y in timed],
            ("serial" if reference is None else "reference"): a,
            ("loaded" if reference is None else "candidate"): b,
            "saving_pct": 100 * (1 - b["wall_s"] / a["wall_s"]),
            "leave_one_seed_out": [
                {
                    "omitted": seed,
                    "saving_pct": 100
                    * (
                        1
                        - sum(y.duration_s or 0 for x, y in timed if x.settings["seed"] != seed)
                        / sum(x.duration_s or 0 for x, y in timed if x.settings["seed"] != seed)
                    )
                    if len(timed_seeds) > 1
                    else None,
                }
                for seed in timed_seeds
            ],
        }
    return {
        "concurrency": w,
        "resolved": n,
        "quality": quality,
        "delta_pp": _delta([quality]),
        "by_seed": {str(k): _counts(v) for k, v in by_seed.items()},
        "leave_one_seed_out": _sensitivity(by_seed),
        "leave_one_case_out": _sensitivity(by_case),
        "by_case": {k: _counts(v) for k, v in by_case.items()},
        "stable_switches": switches,
        "timing": timing,
    }


def _collection_cost(queues: list[Run], passes: int):
    """Account for observed cost even when a queue cannot enter matched timing."""
    measured = [
        (r, r.duration_s)
        for r in queues
        if r.duration_s is not None and math.isfinite(r.duration_s) and r.duration_s > 0
    ]
    wall = sum(seconds for _, seconds in measured)
    complete = (
        bool(queues)
        and len(measured) == len(queues)
        and all(r.ended and not r.interrupted for r in queues)
    )
    return {
        "version": "queue-cost-v1",
        "queues": len(queues),
        "missing_durations": len(queues) - len(measured),
        "unfinished": sum(not r.ended or r.interrupted for r in queues),
        "observed_s": wall if measured else None,
        "timing_ineligible_s": sum(seconds for r, seconds in measured if not _timed(r))
        if measured
        else None,
        "observed_passes_per_hour": 3600 * passes / wall if complete else None,
    }


def report(runs: list[Run]):
    groups = _series(runs)
    seeds = sorted({seed for seed, _ in groups})
    widths = WIDTH_LIMITS[runs[0].protocol.removesuffix("-v1")]
    missing = [
        {"seed": s, "concurrency": w, "missing": 2 - len(groups.get((s, w), []))}
        for s in seeds
        for w in widths
        if len(groups.get((s, w), [])) != 2
    ]
    complete = [
        s
        for s in seeds
        if all(
            len(groups.get((s, w), [])) == 2 and all(_timed(r) for r in groups[s, w])
            for w in widths
        )
    ]
    widths_out = []
    for w in widths:
        rs = [r for s in seeds for r in groups.get((s, w), [])]
        status = Counter(_individual(a) for r in rs for a in r.attempts)
        repeat = _counts(
            _change(_grade(a, x), _grade(b, y))
            for s in seeds
            if len(groups.get((s, w), [])) == 2
            for a, b in [groups[s, w]]
            for x, y in zip(a.attempts, b.attempts, strict=True)
        )
        overlaps = [a.metrics.get("client_overlap_s") for r in rs for a in r.attempts]
        widths_out.append(
            {
                "concurrency": w,
                "attempts": sum(status.values()),
                "passes": status["pass"],
                "failures": status["fail"],
                "unresolved": status["unresolved"],
                "repeats": repeat,
                "overlapped": sum(v is not None and v > 0 for v in overlaps),
                "missing_overlap": overlaps.count(None),
                "collection_cost": _collection_cost(rs, status["pass"]),
            }
        )
    return {
        "version": "width-report-v1",
        "protocol": runs[0].protocol,
        "deployment": _identity(runs[0]),
        "runs": [
            {
                "id": r.id,
                "seed": _integer(r, "seed"),
                "concurrency": _integer(r, "concurrency"),
                "timing_eligible": _timed(r),
                "timing_exclusions": _timing_exclusions(r),
                "comparison_exclusions": _exclusions(r),
                "unresolved_cases": [a.case for a in r.attempts if _individual(a) == "unresolved"],
                "warmup_passes": r.evidence.get("probe_passes"),
            }
            for r in runs
        ],
        "missing": missing,
        "widths": widths_out,
        "comparisons": [_comparison(groups, seeds, w) for w in widths if w != 1],
        "simulated_validator_retries": {
            "complete_seeds": complete,
            "strategies": [
                {"start": w, "retry": v, "estimates": _retries(groups, complete, w, v)}
                for w in widths
                for v in sorted({1, w})
            ],
        },
    }


@app.command("report")
def show(ctx: typer.Context, ids: list[str], archive: Path | None = None):
    """Compare explicit runs for one deployment. Retry costs assume perfect rejection of failures."""
    try:
        result = report([history.read(archive or ctx.obj, rid) for rid in ids])
        output = json.dumps(result, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError) as exc:
        raise typer.BadParameter(
            "Check run IDs, matching settings, fixture order and input evidence."
        ) from exc
    typer.echo(output)


def compare(reference: list[Run], candidate: list[Run]):
    """Pair two deployments at equal width on exactly the selected work."""
    a, b = _series(reference), _series(candidate)
    base, other = reference[0], candidate[0]
    if set(a) != set(b) or any(len(a[k]) != 2 or len(b[k]) != 2 for k in a):
        raise ValueError("Select exactly two queues on both sides of each seed and width.")
    if {r.id for r in reference}.intersection(r.id for r in candidate):
        raise ValueError("Select independent runs.")
    # Deployment identity can differ, the evaluator, workload and sampling policy cannot.
    fields = (
        "snapshot",
        "runner",
        "controller",
        "shared_runner",
        "timing",
        "harness",
        "harness_digest",
        "pi_version",
        "bridge",
        "tools",
        "usage",
        "controlled",
        "grader",
        "reply_validation",
        "quality_budget",
        "timeout_s",
        "pi_output_limit",
        "pi_request_limit",
        "thinking_budget_tokens",
        "reasoning",
        "mapped_effort",
        "sampling",
        "temperature",
        "top_p",
        "top_k",
        "min_p",
        "presence_penalty",
    )
    if (
        base.protocol != other.protocol
        or base.evaluator != other.evaluator
        or any(base.settings.get(k) != other.settings.get(k) for k in fields)
    ):
        raise ValueError("Use the same protocol, evaluator, harness, budgets and sampler.")
    comparisons = []
    for w in sorted({w for s, w in a}):
        seeds = sorted(s for s, n in a if n == w)
        audit = Counter()
        selected = []
        for seed in seeds:
            for x, y in zip(a[seed, w], b[seed, w], strict=True):
                if x.evidence["input_digest"] != y.evidence["input_digest"]:
                    raise ValueError(f"Different frozen inputs for seed {seed}.")
                selected.append([x.id, y.id])
                for i, j in zip(x.attempts, y.attempts, strict=True):
                    if (i.case, i.fixture, i.cap) != (j.case, j.fixture, j.cap):
                        raise ValueError("Different tasks, fixture versions or output limits.")
                    h, k = (
                        i.outcomes.get("initial_request_hash"),
                        j.outcomes.get("initial_request_hash"),
                    )
                    audit["missing" if not h or not k else "same" if h == k else "different"] += 1
        row = _comparison(b, seeds, w, reference=a)
        row["selected_pairs"] = selected
        row["initial_requests"] = {k: audit[k] for k in ("same", "different", "missing")}
        t = row["timing"]
        if t:
            left, right = t["reference"], t["candidate"]
            saved = left["wall_s"] - right["wall_s"]
            deficit = left["passes"] - right["passes"]
            t["break_even_extra_s_per_net_miss"] = saved / deficit if saved * deficit > 0 else None
        comparisons.append(row)
    return {
        "version": "width-contrast-v1",
        "protocol": base.protocol,
        "reference": _identity(base),
        "candidate": _identity(other),
        "comparisons": comparisons,
    }


@app.command("compare")
def contrast(
    ctx: typer.Context,
    reference: list[str] = typer.Option(...),
    candidate: list[str] = typer.Option(...),
    archive: Path | None = None,
):
    """Repeat --reference ID and --candidate ID to name both sides. Gains favor the candidate."""
    try:
        root = archive or ctx.obj
        data = compare(
            [history.read(root, rid) for rid in reference],
            [history.read(root, rid) for rid in candidate],
        )
        output = json.dumps(data, indent=2, allow_nan=False)
    except (OSError, ValueError, TypeError) as exc:
        raise typer.BadParameter(
            "Check explicit queue selections, matched inputs and settings."
        ) from exc
    typer.echo(output)
