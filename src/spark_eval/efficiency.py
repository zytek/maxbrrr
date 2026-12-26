"""Diagnostic summaries. Keep missing counters unknown and failures in cost totals."""

from collections import defaultdict
from statistics import mean, median

from .domain import Attempt, Run


def total(rows: list[Attempt], key: str):
    if key.endswith("_tokens") and any(a.outcomes.get("transport", "ok") != "ok" for a in rows):
        return None
    values = [a.metrics.get(key) for a in rows]
    if not values or any(v is None or v < 0 for v in values):
        return None
    if key == "reasoning_tokens" and any(
        (a.metrics.get("output_tokens") or 0) < (v or 0) for a, v in zip(rows, values, strict=True)
    ):
        return None
    return sum(v or 0 for v in values)


def show(value):
    return "—" if value is None else f"{value:.2f}" if isinstance(value, float) else str(value)


def table(groups):
    out = [
        "| Group | Pass | Strict | Wall s | Out | Reason | Other | Reason % | s/pass | Out/pass | Reason/pass | Limit | Empty | Visible median s (n) |",
        "|---|" + "---:|" * 13,
    ]
    for name, rows in groups:
        if not rows:
            continue
        n = len(rows)
        ok = sum(a.status == "pass" for a in rows)
        strict = (
            sum(a.status == "pass" and a.checks.get("strict", False) for a in rows)
            if all("strict" in a.checks for a in rows)
            else None
        )
        wall, output, reason, empty = [
            total(rows, k)
            for k in ("elapsed_s", "output_tokens", "reasoning_tokens", "empty_answer")
        ]
        other = output - reason if output is not None and reason is not None else None
        share = f"{reason / output:.1%}" if output and reason is not None else None
        visible = [
            v
            for a in rows
            if (v := a.metrics.get("visible_s", a.metrics.get("first_visible_s"))) is not None
        ]
        cap = sum(a.finish == "length" for a in rows) if all(a.finish for a in rows) else None
        resolved = all(a.status in ("pass", "fail") for a in rows)
        cols = [
            name,
            f"{ok}/{n}",
            f"{strict}/{n}" if strict is not None else None,
            wall,
            output,
            reason,
            other,
            share,
            *(
                v / ok if resolved and ok and v is not None else None
                for v in (wall, output, reason)
            ),
            *(f"{v}/{n} ({v / n:.0%})" if v is not None else None for v in (cap, empty)),
            f"{median(visible):.2f} ({len(visible)})" if visible else None,
        ]
        out.append("| " + " | ".join(map(show, cols)) + " |")
    return "\n".join(out)


def cohorts(r: Run):
    groups = defaultdict(list)
    for a in r.attempts:
        if "context" in a.flags:
            label = "Context"
            if a.target:
                label = f"{a.target} tokens" if a.target % 1024 else f"{a.target // 1024}K"
            groups[label].append(a)
        else:
            groups["Tasks"].append(a)
    return list(groups.items())


def summary(r: Run):
    groups = cohorts(r)
    out = [
        "## Reasoning efficiency",
        "",
        table(groups),
        "",
        "Costs include failed requests. Wall is summed task time excluding warmup and external checks. Other is reported output less reasoning. Missing counters stay unknown.",
    ]
    families = defaultdict(list)
    for a in r.attempts:
        if a.family and a.status in ("pass", "fail"):
            families[a.family].append(a.status == "pass")
    unresolved = sum(a.status not in ("pass", "fail") for a in r.attempts)
    if unresolved:
        out.append(
            f"Unresolved or skipped attempts {unresolved}. Pass counts use the full plan. Family scores exclude unresolved attempts."
        )
    if families:
        out.extend(
            [
                "",
                f"Equal-weight family score {mean(mean(v) for v in families.values()):.1%} across {len(families)} families. "
                + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in families.items())
                + ".",
            ]
        )
    if r.settings.get("timing") == "pi-json-v1":
        out += [
            "",
            "| Case | First successful tool start s | Reason before | Tool errors | Repeat reads / shell | Auto retries | Reason after first failed test command |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for a in r.attempts:
            m = a.metrics
            out.append(
                "| "
                + " | ".join(
                    map(
                        show,
                        [
                            a.key,
                            m.get("first_useful_s"),
                            m.get("before_tool_reasoning"),
                            m.get("tool_errors"),
                            f"{m.get('repeated_read', 0)} / {m.get('repeated_bash', 0)}",
                            m.get("retries"),
                            m.get("after_failure_reasoning"),
                        ],
                    )
                )
                + " |"
            )
    if any("execution" in a.outcomes for a in r.attempts):
        out += [
            "",
            "| Case | Family | Target | Cached | Transport | Generation | Format | Extraction | Execution | Scope | Harness | Original | Functional | Strict |",
            "|---|" + "---|" * 13,
        ]
        for a in r.attempts:
            out.append(
                "| "
                + " | ".join(
                    map(
                        show,
                        [
                            a.key,
                            a.family,
                            a.target,
                            a.metrics.get("cached_tokens"),
                            *(
                                a.outcomes.get(k)
                                for k in (
                                    "transport",
                                    "generation",
                                    "formatting",
                                    "extraction",
                                    "execution",
                                    "scope",
                                    "harness",
                                    "previous",
                                    "correctness",
                                )
                            ),
                            a.checks.get("strict"),
                        ],
                    )
                )
                + " |"
            )
    return "\n".join(out)


def paired(x: Run, y: Run, pairs: list[tuple[Attempt, Attempt]]):
    groups = [(label + " " + k, v) for label, r in (("A", x), ("B", y)) for k, v in cohorts(r)]
    for label, idx in (("A", 0), ("B", 1)):
        groups.append(
            (
                label + " both passed",
                [
                    pair[idx]
                    for pair in pairs
                    if pair[0].status == pair[1].status == "pass" and "context" not in pair[0].flags
                ],
            )
        )
    return "## Efficiency including failures and matched successes\n\n" + table(groups)


def sweep(axis, points, results):
    out = [
        "# " + axis.title() + " sweep",
        "",
        "Each point is a separate serial campaign. Mapping is an expectation. Check observed evidence before drawing conclusions.",
        "",
    ]
    groups = []
    for point, r in zip(points, results, strict=True):
        if r is None:
            out.append(f"- {point} skipped, unsupported mapping.")
            continue
        out.append(
            f"- {point} · {r.id} · expected {r.settings['mapped_effort']} · observed {show(r.evidence.get('reasoning'))} · conflicts {', '.join(r.conflicts) or 'none'}"
        )
        groups.extend((point + " " + k, rows) for k, rows in cohorts(r))
    return "\n".join([*out, "", table(groups), ""])


def archive(results: list[Run]):
    out = [
        "# December archive · python-v2",
        "",
        "Historical request times exclude warmups and grading. Settings, coverage and budgets vary. Regrading used the original answer bytes. Context is separate.",
        "",
    ]
    for group in ("coding", "repair", "context"):
        rows = [a for r in results for a in r.attempts if group in a.flags]
        old = sum(a.checks["original_passed"] for a in rows)
        now = sum(a.status == "pass" for a in rows)
        out.append(
            f"- {group} · {old}/{len(rows)} → {now}/{len(rows)} · {sum(a.finish == 'length' for a in rows)} length stops · {sum(a.status == 'error' for a in rows)} unresolved"
        )
    out += ["", "## Changed or unresolved verdicts", ""]
    for r in results:
        for a in r.attempts:
            if a.status != a.outcomes.get("previous"):
                out.append(
                    f"- {r.profile} · {a.case} · {a.outcomes.get('previous')} → {a.status} · {a.outcomes.get('formatting')} · {a.outcomes.get('execution')}"
                )
    out += [
        "",
        "## Coding and repairs",
        "",
        table(
            [
                (f"[{r.profile}]({r.id}.md)", [a for a in r.attempts if "context" not in a.flags])
                for r in results
            ]
        ),
        "",
        "## Repair families",
        "",
        table(
            [
                (case, [a for r in results for a in r.attempts if a.case == case])
                for case in ("pages", "chunks", "settings", "paths")
            ]
        ),
        "",
    ]
    profiles = {r.profile: r for r in results}
    if "q4-high" in profiles and "dec-sgl-medium" in profiles:
        left, right = (profiles[key] for key in ("q4-high", "dec-sgl-medium"))

        def passed(r):
            return {a.key: a for a in r.attempts if a.status == "pass" and "context" not in a.flags}

        x, y = passed(left), passed(right)
        keys = sorted(x.keys() & y.keys())
        out += [
            "## Shared successful tasks across different budgets",
            "",
            f"Descriptive only. Output limits were {left.settings.get('limit')} and {right.settings.get('limit')}. Sampling, reasoning and speculation also differed. These cases do not qualify for controlled timing comparisons.",
            "",
            table([(r.profile, [items[k] for k in keys]) for r, items in ((left, x), (right, y))]),
            "",
            "Included cases · " + ", ".join(keys),
            "",
        ]
    return "\n".join(out)
