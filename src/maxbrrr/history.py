"""Append-only records, eligibility and offline comparison. No inference imports."""

import json
import os
import re
import tempfile
from pathlib import Path
from statistics import median

from . import app_cases, efficiency, hard, inventory, quality, quality_budget
from .config import CRITICAL
from .domain import Attempt, Run, digest, utc
from .workloads import speed_plan, speed_request


def observed_checks(a: Attempt) -> dict[str, bool]:
    """Parsing must succeed before a review's dependent checks are observed."""
    if a.checks.get("answer_format") is False:
        return {k: v for k, v in a.checks.items() if k in ("edit_scope", "answer_format")}
    return a.checks


PI_COLUMNS = {
    "input_tokens": "In",
    "output_tokens": "Out",
    "reasoning_tokens": "Reason",
    "agent_tps": "Output/wall tok/s",
    "startup_s": "Start s",
    "first_visible_s": "Visible s",
    "first_tool_call_s": "First call s",
    "first_edit_s": "First edit s",
    "tool_calls": "Calls",
    "tool_s": "Tool sum s",
    "elapsed_s": "Settled or exit s",
    "validation_s": "Check s",
    "compactions": "Compactions",
    "compaction_s": "Compact s",
    "before_compaction_tokens": "Before",
    "after_compaction_estimate": "After est.",
    "compaction_output_tokens": "Summary out",
    "validated_s": "Total s",
}
STREAM_COLUMNS = {
    "input_tokens": "In",
    "output_tokens": "Out",
    "reasoning_tokens": "Reason",
    "ttft_s": "TTFT s",
    "visible_s": "Visible s",
    "tool_s": "Actionable s",
    "decode_tps": "Client decode tok/s",
    "estimated_tps": "Estimate¹",
    "server_tps": "Server tok/s",
    "e2e_tps": "End-to-end tok/s",
    "elapsed_s": "Wall s",
}
VERSION = "speed-v1"


def fmt(v):
    return "—" if v is None else f"{v:.4g}" if isinstance(v, float) else str(v)


def atomic(path: Path, text: str, *, create=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        f.write(text)
    tmp = Path(f.name)
    try:
        if create:
            os.link(tmp, path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def valid_id(id: str):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,127}", id):
        raise ValueError("invalid identifier")
    return id


def read(root: Path, id: str) -> Run:
    r = Run.model_validate_json((root / "results" / (valid_id(id) + ".json")).read_bytes())
    if r.id != id:
        raise ValueError("identity mismatch")
    return r


def checkpoint(root: Path, r: Run):
    atomic(root / ".local" / "running" / f"{valid_id(r.id)}.json", r.model_dump_json(indent=2))


def checkpointer(root: Path, r: Run):
    """Keep the live stability snapshot bounded. Archive finished trials once."""
    first = 0

    def save():
        nonlocal first
        if r.protocol != "stability-v1" or not r.attempts:
            checkpoint(root, r)
            return
        current = r.attempts[-1].trial
        if r.attempts[first].trial != current:
            path = root / ".local" / "running" / f"{valid_id(r.id)}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as log:
                while r.attempts[first].trial != current:
                    log.write(r.attempts[first].model_dump_json() + "\n")
                    first += 1
        checkpoint(root, r.model_copy(update={"attempts": r.attempts[first:]}))

    return save


def finish(root: Path, r: Run):
    r.ended = utc()
    for a in [r.warmup, *r.attempts]:
        if a and a.status == "running":
            a.status = "interrupted"
    atomic(
        root / "results" / f"{valid_id(r.id)}.json", r.model_dump_json(indent=2) + "\n", create=True
    )
    atomic(root / "reports" / f"{r.id}.md", report(r), create=True)
    for suffix in ("json", "jsonl"):
        (root / ".local" / "running" / f"{r.id}.{suffix}").unlink(missing_ok=True)


def incidents(r: Run) -> list[str]:
    return [
        k
        for k in (
            "engine_restarted",
            "service_restarted",
            "service_oom",
            "service_oom_kill",
            "service_oom_result_max",
            "service_inactive",
        )
        if r.machine.get(k)
    ]


def eligibility(r: Run) -> list[str]:
    reasons = []
    if r.protocol != VERSION:
        return ["only raw-speed promotion is implemented"]
    if r.engine == "openrouter":
        reasons.append("hosted reference")
    if r.settings.get("shared_runner"):
        reasons.append("shared guest workload")
    if (
        r.interrupted
        or not r.ended
        or len(r.attempts) != 10
        or not r.warmup
        or r.warmup.status != "pass"
    ):
        reasons.append("incomplete campaign or warmup")
    if r.conflicts:
        reasons.append("profile conflicts")
    reasons.extend(incidents(r))
    if r.settings.get("purpose") == "validation":
        reasons.append("validation only")
    if r.evidence.get("input_digest") and not (
        r.evidence.get("launch_id") and r.evidence.get("review_digest")
    ):
        reasons.append("review or launch unverified")
    for key in (*CRITICAL, "model", "operator_source"):
        if r.evidence.get(key) in (None, "", "unknown"):
            reasons.append("unverified " + key)
    if r.evidence.get("reasoning") != "off" or r.evidence.get("sampling") != "greedy":
        reasons.append("unexpected reasoning or sampling")
    if not r.duration_s or r.duration_s <= 0:
        reasons.append("missing duration")
    for a, expected in zip(r.attempts, speed_plan(), strict=False):
        if (
            (a.key, a.target, a.cap, a.cache)
            != (expected.key, expected.target, expected.cap, expected.cache)
            or a.fixture != digest(speed_request(expected, "<fresh>"))
            or not re.fullmatch("[0-9a-f]{64}", a.request_hash or "")
        ):
            reasons.append(a.key + " inconsistent plan")
        tool = a.case == "tool"
        if (
            a.status != "pass"
            or a.error
            or not a.checks.get("thinking_off")
            or not a.checks.get("valid_call" if tool else "text")
            or not all(a.checks.values())
            or a.finish not in (("tool_calls", "stop") if tool else ("length", "stop"))
        ):
            reasons.append(a.key + " invalid")
            continue
        required = [
            "input_tokens",
            "output_tokens",
            "elapsed_s",
            "ttft_s",
            "e2e_tps",
            "tool_s" if tool else "visible_s",
        ]
        if (
            any((a.metrics.get(k) or 0) <= 0 for k in required)
            or set(a.flags) - {"unverified_decode", "cache_unknown", "no_reuse"}
            or not (1 if tool else 64) <= (a.metrics.get("output_tokens") or 0) <= (a.cap or 0)
            or abs((a.metrics.get("input_tokens") or 0) - (a.target or 0)) > 0.20 * (a.target or 0)
        ):
            reasons.append(a.key + " unusable")
    return reasons


def pair_issues(a: Attempt, b: Attempt, *, variable_output: bool = False) -> list[str]:
    reasons = []
    if a.finish != b.finish:
        reasons.append("stop_changed")
    for k in ("input_tokens",) if variable_output else ("input_tokens", "output_tokens"):
        x, y = a.metrics.get(k), b.metrics.get(k)
        if not x or not y:
            reasons.append(k + "_missing")
        elif min(x, y) < 0.9 * max(x, y):
            reasons.append(k + "_changed")
    if set(a.flags + b.flags) & {
        "off_target",
        "over_cap",
        "failed_prefix",
        "unexpected_reuse",
        "partial_reuse",
    }:
        reasons.append("workload_changed")
    if ("no_reuse" in a.flags) != ("no_reuse" in b.flags) or ("cache_unknown" in a.flags) != (
        "cache_unknown" in b.flags
    ):
        reasons.append("reuse_evidence_changed")
    ratios = [
        float(a.metrics["cached_tokens"] or 0) / float(a.metrics["input_tokens"] or 1)
        for a in (a, b)
        if a.metrics.get("input_tokens") and a.metrics.get("cached_tokens") is not None
    ]
    if len(ratios) == 1:
        reasons.append("reuse_counter_changed")
    if len(ratios) == 2 and abs(ratios[0] - ratios[1]) > 0.10:
        reasons.append("reuse_fraction_changed")
    return reasons


def scope(r: Run, engine: bool) -> str:
    return "raw-speed-" + (r.engine if engine else "overall")


def reference(root: Path, r: Run, engine: bool) -> Run | None:
    if r.protocol != VERSION:
        raise ValueError("baseline selection currently supports raw speed only")
    path = root / "baselines" / (scope(r, engine) + ".json")
    if not path.exists():
        return None
    record = json.loads(path.read_text())[-1]
    ref = read(root, record["id"])
    if (
        digest(ref.model_dump()) != record["hash"]
        and digest(ref.model_dump(exclude_unset=True)) != record["hash"]
    ):
        raise ValueError("baseline evidence was modified")
    return ref


def promote(root: Path, r: Run, engine: bool):
    import fcntl

    reasons = eligibility(r)
    if reasons:
        raise ValueError(", ".join(reasons))
    path = root / "baselines" / (scope(r, engine) + ".json")
    (root / ".local").mkdir(parents=True, exist_ok=True)
    with (root / ".local" / "baseline.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prev = reference(root, r, engine)
        if prev and (
            prev.id == r.id
            or eligibility(prev)
            or len(matched(prev, r)) != 10
            or any(pair_issues(a, b) for a, b in matched(prev, r))
        ):
            raise ValueError("same run or incompatible reference")
        history = json.loads(path.read_text()) if prev else []
        history.append(
            {
                "id": r.id,
                "at": utc(),
                "hash": digest(r.model_dump()),
                "metrics": ["ttft_s", "elapsed_s", "e2e_tps", "visible_or_tool_s"],
            }
        )
        atomic(path, json.dumps(history, indent=2) + "\n")
    return prev.id if prev else None


def summary(r: Run):
    passed = sum(a.status == "pass" for a in r.attempts)
    prefix = "VALIDATION · " if r.settings.get("purpose") == "validation" else ""
    if not prefix and r.evidence.get("input_digest") and not r.evidence.get("launch_id"):
        prefix = "EXPLORATORY · "
    unresolved = sum(a.status not in ("pass", "fail") for a in r.attempts)
    coverage = f" · {unresolved} unresolved" if unresolved else ""
    return (
        f"{prefix}{r.id} · {r.profile} · {r.protocol} · {passed}/{len(r.attempts)} passed{coverage}"
    )


def recipe_changes(run: Run, label: str = "") -> list[str]:
    notes = quality_budget.changes(run)
    if not notes:
        return []
    return ["## Recipe changes" + label, "", *(f"- {note}" for note in notes), ""]


def report(r: Run) -> str:
    from . import phases

    pi = r.settings.get("timing") == "pi-json-v1"
    columns = PI_COLUMNS if pi else STREAM_COLUMNS
    if r.engine == "openrouter":
        columns = {
            **columns,
            "openrouter_cost_credits": "Reported credits",
            "openrouter_requests": "Requests",
            "openrouter_provider_matches": "Provider matches",
            "openrouter_model_matches": "Model matches",
        }
    out = [
        "# " + summary(r),
        "",
        f"Model `{r.model}` · elapsed {fmt(r.duration_s)} s",
        "",
        *recipe_changes(r),
        "| Case | Outcome | " + " | ".join(columns.values()) + " | Stop | Notes |",
        "|---|---|" + "---:|" * len(columns) + "---|---|",
    ]
    for a in ([r.warmup] if r.warmup else []) + r.attempts:
        cols = [a.key, a.status] + [a.metrics.get(k) for k in columns]
        cols += [a.finish, ", ".join(([a.error] if a.error else []) + a.flags)]
        out.append("| " + " | ".join(map(fmt, cols)) + " |")
    if r.engine == "openrouter":
        out.extend(
            [
                "",
                "Hosted reference. Catalog precision is unverified at runtime. Times include routing and network delays. Missing cost is unknown.",
            ]
        )
    out.extend(phases.report(r.attempts))
    if (pi and r.protocol != "journey-v1") or r.protocol.startswith(
        ("single-", "application-single-", "context-curve", "legacy-dec")
    ):
        out.extend(["", efficiency.summary(r)])
    if pi:
        from . import harness

        out.extend(harness.report(r))
        solved = sum(a.status == "pass" for a in r.attempts)
        total = len(r.attempts)
        if r.protocol == "journey-v1":
            solved, total = int(solved == total == 4), 1
        unresolved = sum(a.status not in ("pass", "fail") for a in r.attempts)
        cost = (
            fmt(r.duration_s / solved)
            if solved and r.duration_s is not None and not r.interrupted and not unresolved
            else "—"
        )
        out.extend(
            [
                "",
                "## End-to-end cost",
                "",
                f"{solved}/{total} strict passes · {cost} wall seconds per pass including failures and grading. Queue time counts once.",
            ]
        )
        if unresolved:
            out.append(
                f"Unresolved attempts · {unresolved}. Check transport, grading and adjudication before comparing costs."
            )
        for a in r.attempts:
            if "timeout_open_tools_v1" in a.metrics:
                m = a.metrics
                out.append(
                    f"Deadline · {a.key} · {m['timeout_open_tools_v1']} open tools "
                    f"({fmt(m.get('timeout_open_tests_v1'))} recognized tests) · "
                    f"oldest open at exit {fmt(m.get('timeout_oldest_open_s_v1'))} s."
                )
    if "review_digest" in r.evidence:
        out.extend(
            [
                "",
                "## Launch checks",
                "",
                f"Requested {r.settings.get('reasoning')} · mapped {r.settings.get('mapped_effort')} · operator per-reply allowance {r.evidence.get('thinking_budget', 'unknown')} · preflight {r.evidence.get('preflight', 'not run')}.",
            ]
        )
        if "probe_passes" in r.evidence:
            probes = str(r.evidence.get("probe_results") or "")
            skips = probes.count(" missing_prerequisite")
            out.append(
                f"Preflight passed {r.evidence['probe_passes']}/6 outside the timer. {probes}"
            )
            if skips:
                out.append(
                    f"Dependent steps skipped · {skips}. These are not additional model responses."
                )
            if detail := r.evidence.get("probe_misses_v1"):
                out.append(f"Invalid replies · {detail}.")
    if r.settings.get("grader") in app_cases.GRADERS:
        from .app_cases import DESCRIPTIONS

        version = str(r.settings["grader"]).removeprefix("application-")
        out.extend(["", f"## Application checks · {version}", ""])
        if budget := r.settings.get("thinking_budget_tokens"):
            cap = r.settings.get("pi_output_limit", r.settings.get("limit"))
            if cap:
                out.append(f"Requested thinking cap · {budget} tokens within {cap} per reply.")
        for a in r.attempts:
            strict = a.outcomes.get("strict_status")
            if strict and strict != a.status and a.status in ("pass", "fail"):
                out.append(f"- {a.key} · Strict v1 {strict}, {version} {a.status}.")
        for a in r.attempts:
            if a.status == "pass":
                continue
            failed = [key for key, passed in a.checks.items() if not passed]
            first = next(iter(failed), None)
            detail = DESCRIPTIONS.get(a.case, {}).get(first or "")
            note = f" · {detail}" if detail else ""
            out.append(f"- {a.key} · {', '.join(failed) or a.error or 'unverified'}{note}")
        out.append(
            "Checks share page state. One failed interaction can affect later results. Use the private gallery to inspect each attempt."
        )
    if r.settings.get("grader") in hard.GRADERS:
        from .test_quality import summary as test_summary

        out.extend(["", test_summary(r.attempts, str(r.settings["grader"]))])
    if (pi or r.settings.get("grader") in app_cases.GRADERS) and any(a.checks for a in r.attempts):
        from .assessment import breakdown, project

        out.extend(["", "## Requirement breakdown · assessment-v1", "", breakdown(project(r))])
    if r.settings.get("seed_override"):
        seed = r.settings.get("seed", "omitted")
        out.append(f"\nGeneration seed request · {seed}. Effective server seed unverified.")
    if r.parent:
        out.append(f"\nLinked original [{r.parent}]({r.parent}.md).")
    from .parallel import is_queue

    if is_queue(r):
        from .parallel import summary as parallel_summary

        out.extend(["", parallel_summary(r)])
    if spec := inventory.report(r.machine):
        out.extend(["", spec])
    if r.machine.get("telemetry_version"):
        from .telemetry import summary as telemetry_summary

        if data := telemetry_summary(r):
            out.extend(["", data])
    if pi:
        out.append(
            "\nTime from Pi launch. Overlapping tool durations are summed. Validation runs separately."
        )
        successes = sum(a.status == "pass" for a in r.attempts)
        if (
            successes
            and r.duration_s
            and r.protocol != "sessions-v1"
            and r.ended
            and not r.interrupted
            and all(a.status in ("pass", "fail") for a in r.attempts)
        ):
            out.append(f"\n{r.duration_s / successes:.2f} campaign seconds per verified success.")
            counts = [a.metrics.get("output_tokens") for a in r.attempts]
            if all(counts):
                out.append(
                    f"{sum(v or 0 for v in counts) / successes:.1f} generated tokens per verified success."
                )
    else:
        out.append(
            "\n¹ Descriptive client estimate. A dash means unavailable. Warmup excluded below."
        )
    out.append("")
    for a in r.attempts:
        if checks := observed_checks(a):
            unknown = len(a.checks) - len(checks)
            out.append(
                f"- {a.key} checks {sum(checks.values())}/{len(checks)}. Failed "
                + (", ".join(k for k, v in checks.items() if not v) or "none")
                + (f". Unobserved after parse failure {unknown}." if unknown else "")
            )
    if r.protocol == VERSION:
        out.extend(
            [
                "",
                "## Prefix and draft counters",
                "",
                "| Case | Cached / input | Draft accepted / proposed | Largest gap s |",
                "|---|---:|---:|---:|",
            ]
        )
        for attempt in r.attempts:
            m = attempt.metrics
            out.append(
                f"| {attempt.key} | {fmt(m.get('cached_tokens'))} / {fmt(m.get('input_tokens'))} | {fmt(m.get('accepted_draft_tokens'))} / {fmt(m.get('draft_tokens'))} | {fmt(m.get('max_gap_s'))} |"
            )
        counts = [a.metrics.get("output_tokens") for a in r.attempts]
        if (
            len(counts) == 10
            and all(counts)
            and all(a.status == "pass" for a in r.attempts)
            and r.duration_s
        ):
            out.append(
                f"\nAggregate {sum(n or 0 for n in counts) / r.duration_s:.2f} tok/s including request overhead."
            )
        out.extend(
            [
                "",
                "## Per-case medians",
                "",
                "| Case | Valid | Decode tok/s | End-to-end tok/s | TTFT s | Wall s |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        groups = {}
        for attempt in r.attempts:
            if attempt.status == "pass":
                key = (attempt.case, attempt.finish, attempt.metrics.get("output_tokens"))
                groups.setdefault(key, []).append(attempt)
        for (case, stop, length), group in groups.items():
            row = [f"{case} ({stop}, {fmt(length)} tokens)", str(len(group))]
            for metric in ("decode_tps", "e2e_tps", "ttft_s", "elapsed_s"):
                values = [v for a in group if (v := a.metrics.get(metric)) is not None]
                row.append(f"{fmt(median(values))} (n={len(values)})" if values else "—")
            out.append("| " + " | ".join(row) + " |")
        out += [
            "",
            "Raw-speed reference eligibility — "
            + (
                "; ".join(eligibility(r))
                or "eligible for TTFT, wall time, end-to-end rate and visible/tool latency only"
            ),
            "Coding quality remains untested.",
        ]
    if pi:
        out.extend(["", quality.outcomes(r)])
        if r.protocol == "diagnostic-v1":
            out.append(f"Diagnostic trials of {r.parent}. Excluded from confirmation totals.")
    if r.protocol == "stability-v1":
        from .stability import summary as stability_summary

        out.extend(["", stability_summary(r)])
    target = {"speed-v1": 180, "agent-probe-v1": 300}.get(r.protocol)
    if target and r.duration_s and r.duration_s > target:
        out.append(f"\nTime target of {target} s exceeded. This is separate from request timeouts.")
    if r.conflicts:
        out.append("\nConflicts — " + ", ".join(r.conflicts))
    out.append("\n## Settings and evidence\n")
    for k in sorted(set(r.settings) | set(r.evidence)):
        out.append(f"- {k} · intended {fmt(r.settings.get(k))} · observed {fmt(r.evidence.get(k))}")
    if any(a.status != "pass" for a in r.attempts):
        from .reliability import diagnostics

        out.extend(diagnostics([r]))
    return "\n".join(out) + "\n"


def matched(x: Run, y: Run) -> list[tuple[Attempt, Attempt]]:
    if x.protocol != y.protocol or any(
        x.settings.get(k) != y.settings.get(k)
        for k in (
            "concurrency",
            "timeout_s",
            "timing",
            "usage",
            "budget_s",
            *quality_budget.KEYS,
            "recovery_prompt",
            "padding_k",
            "bridge",
            "grader",
        )
    ):
        return []

    def key(a):
        return (a.key, a.fixture, a.cache, a.target, a.cap)

    if len({a.key for a in x.attempts}) != len(x.attempts) or len(
        {a.key for a in y.attempts}
    ) != len(y.attempts):
        return []
    right = {key(a): a for a in y.attempts}
    return [(a, right[key(a)]) for a in x.attempts if key(a) in right]


def timing_exclusions(x: Run, y: Run, pairs: list[tuple[Attempt, Attempt]]) -> dict[str, list[str]]:
    """One timing policy for the CLI, Markdown and offline charts."""
    invalid_queue = False
    from .parallel import is_queue

    if x.protocol == y.protocol and is_queue(x) and is_queue(y):
        from .parallel import valid_queue

        invalid_queue = not (valid_queue(x) and valid_queue(y))

    def issues(a: Attempt, b: Attempt) -> list[str]:
        if "openrouter" in (x.engine, y.engine):
            return ["hosted_reference"]
        if x.settings.get("shared_runner") != y.settings.get("shared_runner"):
            return ["shared_runner"]
        if invalid_queue:
            return ["invalid_queue"]
        if x.protocol.startswith(("legacy-dec", "single-", "application-single-", "context-curve")):
            return pair_issues(a, b, variable_output=True)
        if x.protocol in (VERSION, "stability-v1", "parallel-speed-v1", "foreground-v1"):
            reasons = pair_issues(a, b)
            if (
                x.protocol == "stability-v1"
                and a.case in ("short", "edit")
                and not all(item.metrics.get("client_overlap_s") for item in (a, b))
            ):
                reasons.append("unconfirmed_overlap")
            return reasons
        return []

    return {a.key: issues(a, b) for a, b in pairs}


def dimensions(r: Run):
    return {
        **r.settings,
        **{"observed." + k: v for k, v in r.evidence.items()},
        "engine": r.engine,
        "model": r.model,
        "protocol": r.protocol,
        "evaluator": r.evaluator,
        "machine": r.machine.get("host_id"),
        **{"machine." + k: v for k, v in inventory.dimensions(r.machine).items()},
    }


def compare(x: Run, y: Run) -> str:
    pairs = matched(x, y)
    out = [
        "# Comparison",
        "",
        "A " + summary(x),
        "B " + summary(y),
        "",
        *recipe_changes(x, " · A"),
        *recipe_changes(y, " · B"),
        "## Changed dimensions",
        "",
    ]

    if "openrouter" in (x.engine, y.engine):
        out.append(
            "Hosted reference. Compare outcomes and end-to-end observations. Precision, cache and effective prompt may differ."
        )
    da, db = dimensions(x), dimensions(y)
    changes = [k for k in sorted(set(da) | set(db)) if da.get(k) != db.get(k)]
    out.extend(
        [f"- {k} · {fmt(da.get(k))} → {fmt(db.get(k))}" for k in changes]
        or ["No recorded changes."]
    )
    for label, run in (("A", x), ("B", y)):
        warnings = incidents(run) + [
            k
            for k in ("engine_counter_reset", "engine_unreachable", "service_counter_reset")
            if run.machine.get(k)
        ]
        if warnings:
            out.append(label + " reliability warnings — " + ", ".join(warnings))
    if any(k.startswith("machine.") for k in changes):
        out.append(
            "Different machine or software inventory. Treat this as a whole-system comparison."
        )
    if any(r.settings.get("purpose") == "validation" for r in (x, y)):
        out.append("Validation only. Excluded from benchmark conclusions.")
    from .parallel import is_queue

    if x.protocol == y.protocol and is_queue(x) and is_queue(y):
        from .parallel import summary as parallel_summary

        out.extend(["", "## A", parallel_summary(x), "", "## B", parallel_summary(y)])
        if x.protocol == "foreground-v1" and x.settings.get("shared_runner") == y.settings.get(
            "shared_runner"
        ):
            from .parallel import foreground_change

            out.extend(["", foreground_change(x, y)])

    for label, run in (("A", x), ("B", y)):
        if run.settings.get("grader") in hard.GRADERS:
            from .reliability import diagnostics
            from .test_quality import summary as test_summary

            out.extend(
                [
                    "",
                    f"## Deployment {label}",
                    test_summary(run.attempts, str(run.settings["grader"])),
                ]
            )
            if any(a.status != "pass" for a in run.attempts):
                out.extend(diagnostics([run]))
    excluded = timing_exclusions(x, y, pairs)
    timed = [(a, b) for a, b in pairs if not excluded[a.key]]
    if len(timed) < len(pairs):
        out.append(
            "Incompatible measurements are descriptive only. Functional outcomes remain paired."
        )
    if x.conflicts or y.conflicts:
        out.append("Profile conflicts — exploratory comparison only.")
    if x.protocol == y.protocol and x.protocol not in (
        VERSION,
        "stability-v1",
        "parallel-speed-v1",
        "foreground-v1",
    ):
        from . import phases

        out.extend(["", quality.paired(x, y, pairs, timed)])
        if x.settings.get("timing") == y.settings.get("timing") and not (
            x.conflicts or y.conflicts
        ):
            out.extend(phases.comparison(timed))
        if (
            x.protocol.startswith(("legacy-dec", "single-", "application-single-", "context-curve"))
            or x.settings.get("timing") == "pi-json-v1"
        ):
            out.extend(["", efficiency.paired(x, y, timed)])
    out += [
        "",
        f"Matched {len(pairs)} cases. Missing A/B {len(x.attempts) - len(pairs)}/{len(y.attempts) - len(pairs)}.",
        "Paired observations only. Individual warnings require confirmation. Higher rates and lower times are better.",
        "",
        "| Case | A → B | Metric | A | B | Change |",
        "|---|---|---|---:|---:|---:|",
    ]
    columns = PI_COLUMNS if x.settings.get("timing") == "pi-json-v1" else STREAM_COLUMNS
    for a, b in pairs:
        state = f"{a.status} → {b.status}"
        if a.status != "pass" or b.status != "pass":
            note = (
                "new failure"
                if a.status == "pass" and b.status == "fail"
                else "inconclusive or changed outcome"
            )
            if a.error or b.error:
                note += f" ({fmt(a.error)} → {fmt(b.error)})"
            out.append(f"| {a.key} | {state} | {note} | — | — | — |")
            continue
        flags = set(a.flags + b.flags)
        exclusions = excluded[a.key]
        flags.update(exclusions)
        if a.finish != b.finish:
            out.append(f"| {a.key} | {state} | finish | {fmt(a.finish)} | {fmt(b.finish)} | — |")
        for k in columns:
            if k in ("estimated_tps", "server_tps"):
                continue
            v, w = a.metrics.get(k), b.metrics.get(k)
            if v is None and w is None:
                continue
            delta = "—"
            ok = not exclusions
            if k in ("ttft_s", "visible_s", "input_tokens", "output_tokens"):
                ok = not (
                    set(exclusions)
                    - {"stop_changed", "output_tokens_missing", "output_tokens_changed"}
                )
            if k == "decode_tps":
                ok = (
                    ok
                    and x.protocol == VERSION
                    and not any(t.metrics.get("reasoning_tokens") for t in (a, b))
                )
            if k == "tool_s" and columns is PI_COLUMNS:
                flags.add("summed_tool_duration")
            if ok and v and w is not None:
                pct = 100 * (w / v - 1)
                delta = f"{pct:+.1f}%"
                warn, reg = {"ttft_s": (15, 30), "elapsed_s": (10, 20), "decode_tps": (5, 10)}.get(
                    k, (float("inf"), float("inf"))
                )
                loss = -pct if k.endswith("_tps") else pct
                if loss >= reg - 1e-8:
                    delta += " candidate"
                elif loss >= warn - 1e-8:
                    delta += " warning"
            out.append(f"| {a.key} | {state} | {k} | {fmt(v)} | {fmt(w)} | {delta} |")
        if flags:
            out.append(f"| {a.key} | flags | {', '.join(sorted(flags))} | — | — | — |")
    return "\n".join(out) + "\n"
