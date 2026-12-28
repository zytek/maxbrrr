"""Explicit, immutable coding baselines and comparisons on frozen task inputs."""

import fcntl
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Annotated, Literal, NamedTuple

import typer

from . import (
    analysis_tasks,
    harness,
    history,
    parallel,
    pilot_report,
    reliability,
    repeats,
    replay,
    sessions,
    sidecar,
    tasks,
)
from .domain import Attempt, Label, Record, Run, digest, safe_alias, utc

app = typer.Typer(
    no_args_is_help=True, help="Compare Pi campaigns and select a coding baseline offline."
)
Scope = Literal["interactive-c1", "unattended-c2", "unattended-c4"]
_HASH = re.compile(r"[a-f0-9]{64}")


class Proposal(Record):
    version: Literal["coding-v1"] = "coding-v1"
    scope: Scope
    engine_specific: bool
    runs: list[Label]
    session: Label
    confirmation: Label
    reason: Label
    previous: str | None
    hashes: dict[Label, str]


def _key(scope: Scope, engine: str | None):
    return "coding-" + scope + "-" + (history.valid_id(engine) if engine else "overall")


def _read(root: Path, ids: list[str]) -> list[Run]:
    return [history.read(root, i) for i in ids]


def _load(root: Path, scope: Scope, engine: str | None):
    path = root / "baselines" / (_key(scope, engine) + ".json")
    records = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(records, list) or (path.exists() and not records):
        raise ValueError("Malformed baseline history")
    if records:
        last = records[-1]
        proposal = Proposal.model_validate(last["proposal"])
        if (
            digest(proposal.model_dump()) != last["id"]
            or proposal.scope != scope
            or proposal.engine_specific != bool(engine)
        ):
            raise ValueError("Baseline record changed")
        for i, h in proposal.hashes.items():
            if digest(history.read(root, i).model_dump()) != h:
                raise ValueError("Baseline source changed")
    return path, records


def _index(runs: list[Run]):
    keys = {}
    for r in runs:
        k = r.evidence.get("input_digest")
        if not isinstance(k, str) or not _HASH.fullmatch(k) or k in keys:
            raise ValueError("Need distinct frozen workload inputs in each arm")
        keys[k] = r
    return keys


def _exposure(a: Attempt, name: str) -> bool:
    eligible = a.metrics.get("harness_eligible")
    offered = a.metrics.get("harness_offered")
    validated = a.metrics.get("harness_validated")
    if type(eligible) is not int or type(offered) is not int or type(validated) is not int:
        return False
    expected = name == "numbered" or a.case.endswith(("-clean", "-review"))
    if not expected:
        return eligible == offered == validated == 0
    if name == "numbered":
        reads = a.metrics.get("numbered_reads")
        if type(reads) is not int or reads < 1:
            return False
    return eligible == 1 and offered > 0 and offered == validated


def _issues(r: Run):
    reasons = []
    if r.engine == "openrouter":
        reasons.append("hosted reference")
    if not r.ended or r.interrupted or not r.duration_s or r.duration_s <= 0:
        reasons.append("incomplete")
    if r.conflicts or history.incidents(r):
        reasons.append("conflict or incident")
    if (
        r.evidence.get("preflight") != "verified"
        or not _HASH.fullmatch(str(r.evidence.get("review_digest")))
        or not isinstance(r.evidence.get("launch_id"), str)
        or not r.evidence.get("launch_id")
    ):
        reasons.append("review or launch unverified")
    if any(a.status not in ("pass", "fail") for a in r.attempts):
        reasons.append("unresolved")
    name = r.settings.get("harness", "stock")
    if name != "stock" and (
        not isinstance(name, str)
        or name not in harness.VARIANTS
        or not _HASH.fullmatch(str(r.settings.get("harness_digest")))
        or not all(_exposure(a, name) for a in r.attempts)
    ):
        reasons.append("missing or partial harness exposure")
    if any(a.error == "session_leak" for a in r.attempts):
        reasons.append("session leak")
    if r.protocol in ("parallel-agent-v1", "mixed-agent-v1") and r.evidence.get(
        "client_peak"
    ) != r.settings.get("concurrency"):
        reasons.append("unverified concurrency")
    return reasons


def _summary(runs: list[Run]):
    attempts = [a for r in runs for a in r.attempts]
    journey = runs[0].protocol == "journey-v1"
    by_run = [sum(a.status == "pass" for a in r.attempts) for r in runs]
    if journey:
        by_run = [int(n == len(r.attempts) == 4) for n, r in zip(by_run, runs, strict=True)]
    passed = sum(by_run)
    total = len(runs) if journey else len(attempts)
    wall = sum(r.duration_s or 0 for r in runs)
    reliable = all(
        r.duration_s and r.duration_s > 0 and r.ended and not r.interrupted for r in runs
    )
    reliable = reliable and all(a.status in ("pass", "fail") for a in attempts)
    cost = f"{wall / passed:.2f} s/pass" if passed and reliable else "s/pass unavailable"
    return (
        f"{passed}/{total} strict · {cost} · per-run passes {repeats.spread(by_run)} · first useful action {sum(a.metrics.get('first_useful_s') is not None for a in attempts)}/{len(attempts)}",
        wall / passed if passed and reliable else None,
    )


def _pending_review(a: Attempt) -> bool:
    pending = a.metrics.get("review_pending")
    return (
        (a.status, a.error) == ("error", "adjudication_pending")
        and a.case.endswith(("-clean", "-review"))
        and bool(a.fixture and a.answer_hash and _HASH.fullmatch(a.answer_hash))
        and a.checks.get("edit_scope") is True
        and a.checks.get("answer_format") is True
        and a.checks.get("no_pending") is False
        and type(pending) is int
        and pending > 0
    )


class _Cost(NamedTuple):
    wall: float
    passed: int
    pending: int

    def without(self, other: "_Cost") -> "_Cost":
        return _Cost(
            self.wall - other.wall, self.passed - other.passed, self.pending - other.pending
        )


def _cost(r: Run) -> _Cost | None:
    if not r.duration_s or not math.isfinite(r.duration_s) or r.duration_s <= 0:
        return None
    passed = pending = 0
    for a in r.attempts:
        if a.status == "pass":
            if a.error or not a.checks or not all(a.checks.values()):
                return None
            passed += 1
        elif _pending_review(a):
            pending += 1
        elif a.status != "fail" or a.error == "adjudication_pending":
            return None
    if r.protocol == "journey-v1":
        if len(r.attempts) != 4 or pending:
            return None
        passed = int(passed == 4)
    return _Cost(r.duration_s, passed, pending)


def _cost_range(ref: _Cost, candidate: _Cost) -> tuple[float, float] | None:
    # Each extreme assigns every pending judgment in favor of one side.
    if not ref.passed or not candidate.passed or ref.wall <= 0 or candidate.wall <= 0:
        return None
    return (
        candidate.wall * ref.passed / (ref.wall * (candidate.passed + candidate.pending)) - 1,
        candidate.wall * (ref.passed + ref.pending) / (ref.wall * candidate.passed) - 1,
    )


def _sensitivity(pairs: list[tuple[Run, Run]]) -> list[str]:
    """Descriptive leave-one-pair-out range. Never used to qualify a baseline."""
    if len(pairs) < 2:
        return []
    costs = []
    signs = Counter()
    for x, y in pairs:
        ref, candidate = _cost(x), _cost(y)
        if ref is None or candidate is None:
            return []
        costs.append((ref, candidate))
        match _cost_range(ref, candidate):
            case None:
                signs["undefined"] += 1
            case _, high if high < 0:
                signs["cheaper"] += 1
            case low, _ if low > 0:
                signs["costlier"] += 1
            case 0, 0:
                signs["tied"] += 1
            case _:
                signs["uncertain"] += 1

    def total(side: int) -> _Cost:
        group = [p[side] for p in costs]
        return _Cost(
            math.fsum(c.wall for c in group),
            sum(c.passed for c in group),
            sum(c.pending for c in group),
        )

    left, right = total(0), total(1)
    if (bounds := _cost_range(left, right)) is None:
        return []
    out = [
        (
            f"Candidate cost per pass across {len(costs)} matched bundles · "
            f"{signs['cheaper']} cheaper, {signs['costlier']} costlier, {signs['tied']} tied, "
            f"{signs['uncertain']} uncertain, {signs['undefined']} undefined."
        )
    ]
    if left.pending or right.pending:
        out.append(
            f"All bundles, possible cost change if pending reviews resolve either way "
            f"{bounds[0]:+.1%} to {bounds[1]:+.1%}."
        )
    omitted = []
    for ref, candidate in costs:
        result = _cost_range(left.without(ref), right.without(candidate))
        if result is None:
            return [*out, "Leave-one-bundle-out cost change unavailable with zero passes."]
        omitted.append(result)
    out.append(
        f"Leave-one-bundle-out cost change {min(lo for lo, _ in omitted):+.1%} to "
        f"{max(hi for _, hi in omitted):+.1%} across these inputs."
    )
    return out


def comparison(
    left: list[Run], right: list[Run], *, root: Path | None = None
) -> tuple[str, list[str]]:
    """Pair by private-manifest digest, never by list position. Do not silently drop missing pairs."""
    if not left or not right or any(r.settings.get("timing") != "pi-json-v1" for r in left + right):
        raise ValueError("Supply original Pi campaigns")
    repeats.validate([left, right])
    a, b = _index(left), _index(right)
    ra, ca = _summary(left)
    rb, cb = _summary(right)
    problems = []
    eligible = True
    for r in left + right:
        for issue in _issues(r):
            problems.append(f"{r.id} · {issue}")
            if issue != "unresolved":
                eligible = False
    if a.keys() != b.keys():
        eligible = False
        problems.append(
            f"Unpaired workloads · reference only {len(a.keys() - b.keys())}, candidate only {len(b.keys() - a.keys())}"
        )
    if left[0].settings.get("harness", "stock") != right[0].settings.get("harness", "stock"):
        for side, runs in (("Reference", left), ("Candidate", right)):
            if runs[0].settings.get("harness", "stock") != "stock" and not any(
                a.metrics.get("harness_eligible") == 1 for run in runs for a in run.attempts
            ):
                eligible = False
                problems.append(
                    f"{side} has no verified eligible jobs. Cannot attribute a difference to the harness."
                )
    da, db = repeats.dimensions(left[0]), repeats.dimensions(right[0])
    diff = sorted(k for k in da.keys() | db.keys() if da.get(k) != db.get(k))
    out = [
        "# Paired coding comparison",
        f"Reference · {ra}",
        f"Candidate · {rb}",
        "Changed dimensions · " + (", ".join(diff) or "none recorded"),
        "Wall time includes failures and grading. Queue time counts once.",
    ]
    if root is not None:
        missing = 0
        for r in left + right:
            issues = sidecar.issues(root, r)
            if issues is None:
                missing += 1
            elif issues:
                eligible = False
                problems.append(f"{r.id} · service evidence · " + ", ".join(issues))
        if missing:
            out.append(f"Service telemetry unknown for {missing}/{len(left + right)} runs.")
    counts: dict[str, Counter] = defaultdict(Counter)
    ratios = []
    losses = Counter()
    initial = Counter()
    for key in sorted(a.keys() & b.keys()):
        x, y = a[key], b[key]
        if x.settings.get("seed") != y.settings.get("seed"):
            eligible = False
            problems.append(f"{y.id} · requested seed mismatch")
        for p, q in zip(x.attempts, y.attempts, strict=True):
            c = counts[p.case]
            pa = p.outcomes.get("initial_request_hash")
            qa = q.outcomes.get("initial_request_hash")
            initial["missing" if not pa or not qa else "changed" if pa != qa else "same"] += 1
            if {p.status, q.status} - {"pass", "fail"}:
                c["unresolved"] += 1
                continue
            if p.status == q.status == "pass":
                c["both"] += 1
                t, u = p.metrics.get("validated_s"), q.metrics.get("validated_s")
                if t and u and t > 0 and u > 0:
                    ratios.append(u / t)
            elif p.status == q.status == "fail":
                c["neither"] += 1
            elif q.status == "pass":
                c["gained"] += 1
            else:
                c["lost"] += 1
                losses[p.case] += 1
            before, after = history.observed_checks(p), history.observed_checks(q)
            for name in sorted(before.keys() & after.keys()):
                if before[name] != after[name]:
                    direction = "gained." if after[name] else "lost."
                    c[direction + name] += 1
    out.extend(
        [
            "",
            "| Case | Both | Gained | Lost | Neither | Unresolved | Lost checks | Gained checks |",
            "|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for case, c in sorted(counts.items()):
        failed = ", ".join(f"{k[5:]} × {v}" for k, v in sorted(c.items()) if k.startswith("lost."))
        gained = ", ".join(
            f"{k[7:]} × {v}" for k, v in sorted(c.items()) if k.startswith("gained.")
        )
        out.append(
            f"| {case} | {c['both']} | {c['gained']} | {c['lost']} | {c['neither']} | {c['unresolved']} | {failed} | {gained} |"
        )
    out.append(f"\n{len(counts)} distinct cases · {len(a.keys() & b.keys())} matched repeats.")
    out.append(
        f"First request digest · {initial['same']} unchanged, {initial['changed']} changed, {initial['missing']} unknown. Pairing establishes workload identity only. Cache state uncontrolled."
    )
    if (
        eligible
        and left[0].protocol not in ("journey-v1", "sessions-v1")
        and all(map(reliability.complete, left + right))
    ):
        out.extend(
            reliability.interval(
                [
                    (c["gained"] - c["lost"], c["gained"] + c["lost"] + c["both"] + c["neither"])
                    for c in counts.values()
                ]
            )
        )
    else:
        out.append("Paired interval withheld · review coverage and eligibility.")
    if losses:
        problems.append("New strict losses require investigation · " + ", ".join(sorted(losses)))
    if ca and cb and a.keys() == b.keys():
        out.append(f"Observed all-job seconds/pass change {cb / ca - 1:+.1%}.")
    else:
        problems.append("No comparable cost per success")
    if len(left) > 1 or len(right) > 1:
        detail = _sensitivity([(a[k], b[k]) for k in sorted(a)]) if eligible else []
        out.extend(detail or ["Bundle cost sensitivity unavailable."])
    if ratios:
        out.append(
            f"Both-passed median change through grading {median(ratios) - 1:+.1%} (n={len(ratios)})."
        )
    for label, arm in (("Reference", left), ("Candidate", right)):
        solved: dict[str, list[str]] = defaultdict(list)
        for run in arm:
            for job in run.attempts:
                solved[job.case].append(job.status)
        classes = Counter(
            "unresolved"
            if set(v) - {"pass", "fail"}
            else "always"
            if set(v) == {"pass"}
            else "never"
            if set(v) == {"fail"}
            else "sometimes"
            for v in solved.values()
        )
        out.append(
            f"{label} case consistency · {classes['always']} always, {classes['sometimes']} sometimes, {classes['never']} never, {classes['unresolved']} unresolved."
        )
    if len(counts) > 1:
        contributions = {k: v["gained"] - v["lost"] for k, v in counts.items()}
        biggest = max(contributions, key=lambda k: abs(contributions[k]))
        out.append(
            f"Net change on resolved pairs {sum(contributions.values()):+d}. "
            f"Excluding {biggest}, {sum(contributions.values()) - contributions[biggest]:+d}. "
            "Unresolved and unmatched jobs are excluded here."
        )
    if ratios and median(ratios) >= 1.10:
        out.append(
            "Slowdown candidate (≥20%)." if median(ratios) >= 1.20 else "Slowdown warning (≥10%)."
        )
    for label, arm in (("Reference", left), ("Candidate", right)):
        out.extend(["", f"## {label} diagnostics", *reliability.diagnostics(arm)])
        if eligible and len(arm) > 1:
            out.extend(reliability.retry_summary(arm, len(arm), 5))
    out += ["", *["- " + p for p in problems]]
    out.append(
        "Regression detected in paired strict outcomes."
        if losses
        else "Insufficient evidence for replacement."
        if problems
        else "No strict regression observed in this coverage. Review changes and run confirmation before promotion."
    )
    return "\n".join(out), problems


def _checks(task: Path) -> set[str]:
    if task.parent.name == "analysis":
        checks, _ = analysis_tasks.score(task, "")
    else:
        checks = json.loads((task / "task.json").read_text())["checks"]
    return {"edit_scope", *checks}


def _check(root: Path, scope: Scope, runs: list[Run], session: Run, confirmation: Run):
    repeats.validate([runs])
    if any(r.settings.get("shared_runner") for r in [*runs, session, confirmation]):
        raise ValueError("Shared guest evidence is excluded from coding baseline selection.")
    _index(runs)
    if len(runs) < 5 or len({r.evidence.get("launch_id") for r in runs}) < 2:
        raise ValueError("Need five original runs across at least two launches")
    if len({r.id for r in [*runs, session, confirmation]}) != len(runs) + 2:
        raise ValueError("Repeated evidence")
    ref = runs[0]
    width = int(scope[-1])
    expected = ("full-v1",) if width == 1 else ("mixed-agent-v1", "parallel-agent-v1")
    if ref.protocol not in expected or ref.settings.get("concurrency", 1) != width:
        raise ValueError("Wrong suite or concurrency for this scope")
    if session.protocol != "sessions-v1" or confirmation.protocol != "confirmation-v1":
        raise ValueError("Supply sessions and confirmation runs")
    padding = int(str(session.settings.get("padding_k", 0)))
    if [(a.key, a.fixture, a.cache) for a in session.attempts] != [
        (a.key, a.fixture, a.cache) for a in sessions.plan(padding)
    ]:
        raise ValueError("Incomplete session check")
    jobs = (
        tasks.select(root, "full", None, 1)
        if width == 1
        else parallel.plan(root, ref.protocol.removesuffix("-v1"), width)
    )
    expected_checks = {
        name: _checks(task)
        for name, task in tasks.fixtures(root).items()
        if name in tasks.SUITES["confirmation"]
    }
    for r in [*runs, session, confirmation]:
        if issues := sidecar.issues(root, r):
            raise ValueError(f"{r.id} · service evidence · " + ", ".join(issues))
        if (
            _issues(r)
            or r.settings.get("purpose") == "validation"
            or r.settings.get("timing") != "pi-json-v1"
        ):
            raise ValueError(f"{r.id} lacks complete, verified Pi evidence")
        if not any(a.status == "pass" for a in r.attempts):
            raise ValueError("No verified successes")
        if (r.profile, r.engine, r.model, r.evaluator) != (
            ref.profile,
            ref.engine,
            ref.model,
            ref.evaluator,
        ):
            raise ValueError("Verification setup changed")
        changes = {"protocol", "concurrency", "compact_at", "padding_k", "timeout_s"}
        if {k: v for k, v in repeats.dimensions(ref).items() if k not in changes} != {
            k: v for k, v in repeats.dimensions(r).items() if k not in changes
        }:
            raise ValueError("Confirmation configuration changed")
        replay._options(root, r, replay.load(root, r))
        if r is session:
            if any(
                a.status != "pass" or a.checks != {"answer": True, "isolated": True, "tools": True}
                for a in r.attempts
            ):
                raise ValueError("Session integrity not established")
            continue
        required = tasks.select(root, "confirmation", None, None) if r is confirmation else jobs
        if [(a.key, a.fixture) for a in r.attempts] != [(a.key, a.fixture) for a in required]:
            raise ValueError("Incomplete or changed coding fixture plan")
        if any(
            a.status == "pass"
            and (a.checks.keys() != expected_checks[a.case] or not all(a.checks.values()))
            for a in r.attempts
        ):
            raise ValueError("Strict success lacks passing checks")


def _propose(
    root: Path,
    scope: Scope,
    ids: list[str],
    session: str,
    confirmation: str,
    reason: str,
    engine: bool,
):
    runs = _read(root, ids)
    s, c = history.read(root, session), history.read(root, confirmation)
    _check(root, scope, runs, s, c)
    if safe_alias(reason) != reason:
        raise ValueError("Use a short public reason label")
    path, records = _load(root, scope, runs[0].engine if engine else None)
    if records:
        old = Proposal.model_validate(records[-1]["proposal"])
        prev = _read(root, old.runs)
        for left, right in ((prev, runs), ([history.read(root, old.confirmation)], [c])):
            _, errors = comparison(left, right, root=root)
            if errors:
                raise ValueError("Replacement evidence incomplete or new losses")
    proposal = Proposal(
        scope=scope,
        engine_specific=engine,
        runs=ids,
        session=session,
        confirmation=confirmation,
        reason=reason,
        previous=records[-1]["id"] if records else None,
        hashes={r.id: digest(r.model_dump()) for r in [*runs, s, c]},
    )
    return proposal, path, records


app.command("pilot")(pilot_report.command)


@app.command()
def compare(
    ctx: typer.Context,
    ids: list[str],
    against: list[str] | None = None,
    baseline: Scope | None = None,
    engine: bool = False,
):
    """Compare reference IDs to --against IDs, or candidate IDs to a named baseline."""
    root: Path = ctx.obj
    try:
        if bool(against) == bool(baseline) or (engine and not baseline):
            raise ValueError("Choose --against or --baseline")
        left = _read(root, ids)
        if baseline:
            _, records = _load(root, baseline, left[0].engine if engine else None)
            if not records:
                raise ValueError("No selected baseline")
            right = left
            left = _read(root, records[-1]["proposal"]["runs"])
        else:
            right = _read(root, against or [])
        report, _ = comparison(left, right, root=root)
        for r in left + right:
            replay._options(root, r, replay.load(root, r))
        typer.echo(report)
    except (OSError, ValueError, TypeError, KeyError) as e:
        raise typer.BadParameter(str(e)) from e


@app.command()
def propose(
    ctx: typer.Context,
    scope: Scope,
    ids: list[str],
    session: Annotated[str, typer.Option()],
    confirmation: Annotated[str, typer.Option()],
    reason: Annotated[str, typer.Option()],
    engine: bool = False,
):
    """Validate a candidate without moving a baseline. Include session and confirmation IDs."""
    root: Path = ctx.obj
    try:
        p, _, _ = _propose(root, scope, ids, session, confirmation, reason, engine)
        key = digest(p.model_dump())
        history.atomic(
            root / ".local" / "proposals" / (key + ".json"), p.model_dump_json(), create=True
        )
        typer.echo(f"Proposal {key}. No baseline changed.")
        if any(sidecar.issues(root, r) is None for r in _read(root, [*ids, session, confirmation])):
            typer.echo(
                "Service telemetry missing for some runs. Service stability remains unverified."
            )
    except (OSError, ValueError, TypeError, KeyError) as e:
        raise typer.BadParameter(str(e)) from e


@app.command()
def promote(ctx: typer.Context, proposal: str):
    """Select an inspected proposal explicitly after rechecking all evidence."""
    root: Path = ctx.obj
    try:
        if not _HASH.fullmatch(proposal):
            raise ValueError("Invalid proposal ID")
        p = Proposal.model_validate_json(
            (root / ".local" / "proposals" / (proposal + ".json")).read_bytes()
        )
        with (root / ".local" / "baseline.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            verified, path, records = _propose(
                root, p.scope, p.runs, p.session, p.confirmation, p.reason, p.engine_specific
            )
            if p != verified or digest(p.model_dump()) != proposal:
                raise ValueError("Proposal stale or changed")
            records.append({"id": proposal, "at": utc(), "proposal": p.model_dump()})
            history.atomic(path, json.dumps(records, indent=2) + "\n")
        typer.echo(f"Selected {proposal} for {p.scope}.")
    except (OSError, ValueError, TypeError, KeyError) as e:
        raise typer.BadParameter(str(e)) from e
