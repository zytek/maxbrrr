"""Offline v1 summaries. Never modify strict grades, timing or baseline eligibility."""

import random
import re
from collections import Counter, defaultdict
from math import ceil, comb
from statistics import mean, stdev

from . import history
from .domain import Attempt, Run

REASONS = {
    "inference transport": {
        "pi_transport",
        "pi_disconnect",
        "pi_http",
        "transport_error",
        "http_error",
        "disconnect",
        "pi_http_error",
    },
    "prerequisite unavailable": {"missing_prerequisite"},
    "inference server": {"pi_server_error", "server_error"},
    "evaluation environment": {
        "missing_toolchain",
        "grader_timeout",
        "grader_error",
        "pi_setup",
        "pi_process",
        "private_endpoint_denied",
        "sandbox",
        "size_unverified",
        "unknown_context",
    },
    "response protocol": {
        "pi_malformed",
        "pi_protocol",
        "pi_request",
        "pi_invalid_usage",
        "invalid_usage",
        "model_mismatch",
        "pi_request_mismatch",
        "pi_truncated",
        "pi_model_mismatch",
        "malformed",
    },
    "budget": {
        "pi_timeout",
        "pi_length",
        "pi_request_limit",
        "pi_over_cap",
        "timeout",
        "length",
        "over_cap",
    },
    "session isolation": {"session_leak"},
    "context capacity": {"capacity_unknown", "capacity_exceeded"},
    "journey state": {"invalid_snapshot", "handoff", "history_missing"},
    "answer format": {"empty", "ambiguous", "unclosed", "unexpected_response"},
    "candidate execution": {"runtime", "syntax", "aborted", "output_limit"},
    "failed assertion": {"assertion"},
    "compaction": {"pi_compaction"},
    "pending review": {"adjudication_pending"},
    "edit scope": {"edit_scope"},
}


def reason(a: Attempt) -> str:
    if a.status in ("pending", "running", "interrupted"):
        return "unfinished"
    for label, errors in REASONS.items():
        if a.error in errors:
            return label
    if a.status == "fail":
        if "tests_present" in a.checks:
            if a.checks.get("implementation") is False:
                return "missing implementation"
            if a.checks.get("build") is False:
                return "build failure"
            if any(not v for k, v in a.checks.items() if k.startswith("control_")):
                return "existing behavior"
            if any(not v for k, v in a.checks.items() if k.startswith("challenge_")):
                return "requested behavior"
            return "regression tests"
        for key, label in (
            ("edit_scope", "edit scope"),
            ("answer_format", "answer format"),
            ("complete", "incomplete response"),
            ("no_action", "unexpected tool"),
            ("single_call", "tool count"),
            ("tool", "tool selection"),
            ("utf8_bytes", "tool content bytes"),
            ("arguments", "tool arguments"),
            ("no_false_positives", "false finding"),
            ("all_defects", "missed finding"),
            ("location", "citation"),
            ("evidence", "citation"),
            ("trace", "investigation trace"),
            ("cause", "investigation cause"),
            ("regression_test", "regression test"),
        ):
            if a.checks.get(key) is False:
                return label
        if a.error == "session_check":
            return "session tools" if a.checks.get("tools") is False else "session answer"
        if a.checks.get("answer") is False:
            return "answer mismatch"
        if a.error == "invalid_response":
            return "response protocol"
        if a.error == "requirements":
            return "unmet requirements"
    return "unknown"


def failure_rows(runs: list[Run]):
    """Only derived labels, public keys and observed numeric signals leave this function."""
    signals = (
        "tool_errors",
        "files_inspected",
        "repeated_read",
        "repeated_bash",
        "compactions",
        "timeout_open_tests_v1",
        "timeout_open_tools_v1",
        "empty_answer",
    )
    for run in runs:
        for attempt in run.attempts:
            if attempt.status == "pass":
                continue
            from .hard import failure_details

            details = failure_details(attempt)
            yield {
                **({"details": details} if details else {}),
                "run": run.id,
                "attempt": attempt.key,
                "status": attempt.status,
                "category": reason(attempt),
                "observations": {key: attempt.metrics.get(key) for key in signals},
            }


def diagnostics(runs: list[Run]) -> list[str]:
    rows = defaultdict(list)
    details = []
    for row in failure_rows(runs):
        rows[row["category"]].append(row)
        if row.get("details"):
            details.append(f"\n**{row['run']} · {row['attempt']}**")
            details.extend(f"- {message}" for message in row["details"])
    out = [
        "",
        "### Failure evidence v1",
        "One observed category per non-pass. Tool errors are associated observations only.",
    ]
    if not rows:
        return out + ["No recorded non-passes."]
    out += [
        "",
        "| Category | Failed | Unresolved | With tool errors / observed | Run and attempt |",
        "|---|---:|---:|---:|---|",
    ]
    for label, items in sorted(rows.items()):
        failed = sum(row["status"] == "fail" for row in items)
        tools = [v for row in items if (v := row["observations"]["tool_errors"]) is not None]
        examples = ", ".join(f"{row['run']}/{row['attempt']}" for row in items[:6])
        if len(items) > 6:
            examples += f" (+{len(items) - 6} more)"
        out.append(
            f"| {label} | {failed} | {len(items) - failed} | {sum(v > 0 for v in tools)}/{len(tools)} | {examples} |"
        )
    if details:
        out.extend(["", "#### Failed checks", "Several checks can reflect one defect.", *details])
    observations = [row["observations"] for items in rows.values() for row in items]
    out += ["", "Associated observations among recorded non-passes · positive / available"]
    for key in observations[0]:
        values = [obs[key] for obs in observations if obs[key] is not None]
        if values:
            out.append(f"- {key} · {sum(v > 0 for v in values)}/{len(values)}")
    return out


def complete(r: Run) -> bool:
    return bool(
        r.ended
        and not r.interrupted
        and not r.conflicts
        and not history.incidents(r)
        and (not r.warmup or r.warmup.status == "pass")
        and all(a.status in ("pass", "fail") and a.error != "session_leak" for a in r.attempts)
    )


def retry_summary(runs: list[Run], n: int, target_pp: float) -> list[str]:
    if runs[0].protocol in ("journey-v1", "sessions-v1"):
        return ["Retry estimates withheld for dependent stages."]
    if len(runs) != n or n < 2 or not all(map(complete, runs)):
        return ["Repeat precision and retry estimates withheld · need complete clean repeats."]
    scores = [100 * sum(a.status == "pass" for a in r.attempts) / len(r.attempts) for r in runs]
    sd = stdev(scores)
    out = [f"Within-configuration run pass-rate SD {sd:.2f} pp across {n} repeats."]
    launches = [r.evidence.get("launch_id") for r in runs]
    if any(launches) and len(set(launches)) != n:
        out.append("Precision planning withheld · shared launches.")
    elif sd and n >= 5:
        needed = max(n, ceil((1.96 * sd / target_pp) ** 2))
        out.append(
            f"Planning only · about {needed} total independent runs for ±{target_pp:g} pp at 95% under stable run variance. Shared launches can invalidate this estimate."
        )
    else:
        out.append("Precision planning unavailable · need five or more repeats and nonzero spread.")
    # Each trial position has exactly one observation per repeat.
    successes = [
        sum(a.status == "pass" for a in column)
        for column in zip(*(r.attempts for r in runs), strict=True)
    ]
    for k in sorted({1, 2, n}):
        any_pass = mean(1 - comb(n - c, k) / comb(n, k) for c in successes)
        all_pass = mean(comb(c, k) / comb(n, k) for c in successes)
        out.append(
            f"Observed pass@{k} {any_pass:.1%} · all {k} pass {all_pass:.1%} (without replacement)."
        )
    return out


def paired(a: list[Run], b: list[Run], n: int) -> list[str]:
    unavailable = ["Paired statistics withheld · incomplete, incompatible or unverified pairing."]
    if len(a) != n or len(b) != n:
        return unavailable
    frozen = any("input_digest" in r.evidence for r in a + b)

    def key(r: Run):
        return r.evidence.get("input_digest") if frozen else r.settings.get("seed")

    keys = [key(r) for r in a]
    if (
        keys != [key(r) for r in b]
        or len(set(keys)) != n
        or any(
            not re.fullmatch("[0-9a-f]{64}", str(k)) if frozen else type(k) is not int for k in keys
        )
    ):
        return unavailable
    counts = Counter()
    by_case = defaultdict(Counter)
    for x, y in zip(a, b, strict=True):
        for left, right in zip(x.attempts, y.attempts, strict=True):
            if left.status not in ("pass", "fail") or right.status not in ("pass", "fail"):
                counts["unresolved"] += 1
                by_case[left.case]["unresolved"] += 1
                continue
            delta = int(right.status == "pass") - int(left.status == "pass")
            label = "win" if delta > 0 else "loss" if delta < 0 else "both " + left.status
            counts[label] += 1
            by_case[left.case][label] += 1
    out = [
        "",
        "### Paired strict outcomes v1 · B versus A",
        " · ".join(
            f"{label} {counts[label]}"
            for label in ("win", "loss", "both pass", "both fail", "unresolved")
        ),
    ]
    out += [
        "",
        "| Case | B wins | B losses | Both pass | Both fail | Unresolved |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for case, c in by_case.items():
        out.append(
            f"| {case} | {c['win']} | {c['loss']} | {c['both pass']} | {c['both fail']} | {c['unresolved']} |"
        )
    out.append("")
    if (
        not all(map(complete, a + b))
        or any(x.settings.get("seed") != y.settings.get("seed") for x, y in zip(a, b, strict=True))
        or a[0].protocol in ("journey-v1", "sessions-v1")
        or any(
            r.settings.get("harness", "stock") != "stock"
            or (frozen and not r.evidence.get("launch_id"))
            for r in a + b
        )
    ):
        return out + [
            "Interval withheld · unresolved, incident, seed mismatch, dependent stages or exposure requires review."
        ]
    return out + interval([(c["win"] - c["loss"], c.total()) for c in by_case.values()])


def interval(values: list[tuple[int, int]]) -> list[str]:
    """Resample entire cases, retaining every trial and repeat and its denominator."""
    out: list[str] = []
    values = sorted(values)

    def rate(rows):
        return 100 * sum(x for x, _ in rows) / sum(y for _, y in rows)

    out.append(f"Pass-rate change {rate(values):+.2f} pp · {len(values)} task clusters.")
    if len(values) < 5 or len({s / m for s, m in values}) == 1:
        return out + ["Interval withheld · fewer than five tasks or no between-task variation."]
    rng = random.Random(101)
    samples = sorted(rate(rng.choices(values, k=len(values))) for _ in range(4000))
    return out + [
        f"Exploratory 95% task-cluster bootstrap interval [{samples[99]:+.2f}, {samples[3899]:+.2f}] pp. Conditional on observed launches and repeats."
    ]
