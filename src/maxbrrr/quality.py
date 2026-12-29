"""Descriptive paired evidence. Never average away a newly broken case."""

from collections import Counter, defaultdict
from statistics import median

from .domain import WIDTH_PROTOCOLS, Attempt, Run


def ratio(a: int, b: int) -> str:
    return f"{a}/{b} ({a / b:.1%})" if b else "unavailable"


def outcomes(r: Run) -> str:
    completed = [a for a in r.attempts if a.status in ("pass", "fail")]
    first = [a for a in r.attempts if a.trial == 1]
    out = [
        "## Quality evidence",
        "",
        (
            f"First attempts passed {ratio(sum(a.status == 'pass' for a in first), len(first))}. "
            f"Graded {len(completed)}/{len(r.attempts)} attempts. "
            f"Unresolved {len(r.attempts) - len(completed)}."
        ),
    ]
    review = [a for a in completed if "review_tp" in a.metrics]
    if review:

        def total(key: str):
            return sum(int(a.metrics.get("review_" + key) or 0) for a in review)

        tp, fp, fn = total("tp"), total("fp"), total("fn")
        out.append(
            f"Review precision {ratio(tp, tp + fp)} · recall {ratio(tp, tp + fn)} · false positives {fp} · missed {fn} · duplicates {total('duplicates')}."
        )
    grouped = defaultdict(set)
    for a in completed:
        grouped[a.case].add(a.status)
    mixed = [k for k, v in grouped.items() if len(v) > 1]
    if mixed:
        out.append("Intermittent outcomes — " + ", ".join(mixed))
    return "\n".join(out)


def wall_change(timed: list[tuple[Attempt, Attempt]]) -> str | None:
    ratios = [
        float(b.metrics["elapsed_s"] or 0) / float(a.metrics["elapsed_s"] or 1)
        for a, b in timed
        if a.status == b.status == "pass"
        and a.metrics.get("elapsed_s")
        and b.metrics.get("elapsed_s")
    ]
    if ratios:
        return f"Paired successful wall-time change, n={len(ratios)} · median {median(ratios) - 1:+.1%} · range {min(ratios) - 1:+.1%} to {max(ratios) - 1:+.1%}."
    return None


def paired(
    x: Run, y: Run, pairs: list[tuple[Attempt, Attempt]], timed: list[tuple[Attempt, Attempt]]
) -> str:
    from .history import incidents

    outcomes = Counter((a.status, b.status) for a, b in pairs)
    wins = [a.case for a, b in pairs if a.status == "fail" and b.status == "pass"]
    losses = [a.case for a, b in pairs if a.status == "pass" and b.status == "fail"]
    unresolved = sum(
        n
        for (a, b), n in outcomes.items()
        if a not in ("pass", "fail") or b not in ("pass", "fail")
    )
    successes = outcomes["pass", "pass"]
    out = [
        f"Both passed {successes} · both failed {outcomes['fail', 'fail']} · gained {len(wins)} · lost {len(losses)} · unresolved {unresolved}."
    ]
    if wins:
        out.append("Gained — " + ", ".join(sorted(set(wins))))
    if losses:
        out.append("Lost — " + ", ".join(sorted(set(losses))))
    if change := wall_change(timed):
        out.append(change)
    incomplete = bool(
        not pairs
        or unresolved
        or x.settings.get("purpose") == "validation"
        or y.settings.get("purpose") == "validation"
        or incidents(x)
        or incidents(y)
        or x.interrupted
        or y.interrupted
        or x.conflicts
        or y.conflicts
        or len(x.attempts) != len(pairs)
        or len(y.attempts) != len(pairs)
    )
    for case in sorted(set(losses)):
        matched = [(a, b) for a, b in pairs if a.case == case]
        bad = sum(a.status == "pass" and b.status == "fail" for a, b in matched)
        if incomplete:
            continue
        if len({a.status for a, _ in matched}) > 1 or len({b.status for _, b in matched}) > 1:
            out.append(f"{case} — intermittent failure. Keep the decision open.")
        elif bad >= 2:
            out.append(f"{case} — reproduced regression on {bad} paired trials.")
        elif x.settings.get("timing") == "pi-json-v1" and x.protocol not in (
            "sessions-v1",
            "diagnostic-v1",
            "parallel-agent-v1",
            "mixed-agent-v1",
            *WIDTH_PROTOCOLS,
        ):
            out.append(
                f"{case} — first loss. Schedule two diagnostic trials on each available profile with `brrr recheck {x.id} {y.id} --side candidate` or `--side reference`."
            )
    if any(a.error == "session_leak" for a in y.attempts):
        out.append("Isolation failure. Block promotion.")
    elif incomplete:
        out.append("Insufficient evidence. Resolve incomplete or conflicting observations.")
    elif losses:
        out.append("Investigate every loss. Keep diagnostic reruns separate from confirmation.")
    else:
        out.append(
            "No new failure observed in the matched cases. This does not establish equivalent capability."
        )
    return "\n\n".join(out)
