"""M4 fixed queues. Caller owns the endpoint. Client overlap never proves GPU overlap."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

from . import intervals, quality_budget, single, tasks, workloads
from .config import Profile
from .domain import WIDTH_LIMITS, WIDTH_PROTOCOLS, Attempt, Run, digest

SUITES = ("parallel-speed", "parallel-agent", "mixed-agent", *WIDTH_LIMITS, "foreground")
WIDTHS = (1, 2, 3, 4, 8)

# These suites have independent cases. Their normal fixture order is preserved.
FLEXIBLE = ("full", "expansion", "application", "application-single")
QUALITY_WIDTHS = {**{suite: (1, 2, 3, 4) for suite in FLEXIBLE}, "repository-hard": (1, 2)}
SCORED = {suite + "-v1": suite for suite in QUALITY_WIDTHS} | {
    "mixed-agent-v1": "full",
    **{protocol: "full" for protocol in WIDTH_PROTOCOLS},
    "application-single-v1": "application",
    "width-repository-v1": "repository",
    "width-app-v1": "application",
}


def is_queue(run: Run) -> bool:
    suite = run.protocol.removesuffix("-v1")
    width = run.settings.get("concurrency")
    return run.protocol.endswith("-v1") and (
        suite in SUITES or (width != 1 and width in QUALITY_WIDTHS.get(suite, ()))
    )


STUDY = (
    "go-labels-investigation",
    "python-frames-investigation",
    "bash-count-investigation",
    "typescript-routes-review",
    "bash-manifest-fix",
    "python-pagination-fix",
    "bash-dispatch-review",
    "typescript-config-fix",
)


HOLDOUT = (
    "go-cancellation-fix",
    "python-batches-review",
    "python-spans-clean",
    "go-snapshots-review",
    "go-leases-clean",
    "typescript-quota-clean",
    "typescript-prices-investigation",
    "bash-filter-clean",
)


def panel_fixtures(suite: str):
    if suite == "width-holdout":
        return HOLDOUT
    if suite in ("width-panel", "width-study"):
        return STUDY
    return tasks.SUITES[SCORED[suite + "-v1"]]


def panel_cases(suite: str, seed: int | None) -> list[str]:
    if suite not in WIDTH_LIMITS or type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("A width panel requires an explicit 32-bit nonnegative sampling seed.")
    cases = panel_fixtures(suite)
    return sorted(cases, key=lambda k: digest([seed, k]))


def plan(root: Path, suite: str, width: int, seed=None):
    if width not in WIDTHS:
        raise ValueError("invalid width")
    if suite in WIDTH_LIMITS:
        if width not in WIDTH_LIMITS[suite]:
            raise ValueError(f"{suite} requires a width in {WIDTH_LIMITS[suite]}.")
        available = {a.case: a for a in tasks.select(root, SCORED[suite + "-v1"], None, 1)}
        # Deterministic order and pairings independent of host, width and completion time.
        return [available[k] for k in panel_cases(suite, seed)]
    if suite == "mixed-agent":
        # Identical submitted work at every width, interleaved by language and kind.
        rows = tasks.select(root, "full", None, 1)
        return [rows[n] for n in (0, 7, 11, 15, 1, 10, 14, 6, 2, 13, 5, 9, 3, 4, 8, 12)]
    if suite == "parallel-agent":
        return tasks.select(root, "agent", None, 4)
    if suite == "parallel-speed":
        return [
            Attempt(case=case, trial=n, target=size, cap=128, cache="fresh")
            for n in range(1, 9)
            for case, size in (("short", 512), ("edit", 8192))
        ]
    queue = []
    for n, case in enumerate(("short", "tool", "short", "tool"), 1):
        for slot in range(width - 1):
            queue.append(
                Attempt(
                    case="analysis",
                    trial=(n - 1) * 7 + slot + 1,
                    target=32768,
                    cap=256,
                    cache="fresh",
                    flags=["background"],
                )
            )
        queue.append(
            Attempt(
                case=case,
                trial=n,
                target=512 if case == "short" else 2048,
                cap=128,
                cache="fresh",
                flags=["foreground"],
            )
        )
    return queue


def annotate(queue: list[Attempt], spans: dict[str, list[intervals.Span]], start: float):
    for a in queue:
        own = spans.get(a.key, [])
        if not own:
            continue
        a.metrics.update(
            first_request_s=own[0][0] - start, last_request_s=own[-1][1] - start, requests=len(own)
        )
        for i, (begin, end) in enumerate(own):
            a.metrics[f"dispatch_{i}_s"] = begin - start
            a.metrics[f"complete_{i}_s"] = end - start
        # Union intersections so three simultaneous peers cannot triple the duration.
        intersections = sorted(
            (max(x, u), min(y, v))
            for x, y in own
            for k, other in spans.items()
            if k != a.key
            for u, v in other
            if min(y, v) > max(x, u)
        )
        prev = 0
        overlap = 0.0
        for left, right in intersections:
            overlap += max(0, right - max(left, prev))
            prev = max(prev, right)
        a.metrics["client_overlap_s"] = overlap
        if "foreground" in a.flags:
            event = a.metrics.get("tool_s" if a.case == "tool" else "visible_s")
            a.metrics["useful_s"] = event
            if event is not None:
                a.metrics["peers_at_dispatch"] = sum(
                    u <= own[0][0] < v for k, other in spans.items() if k != a.key for u, v in other
                )
    events = sorted(
        (t, delta) for group in spans.values() for x, y in group for t, delta in ((x, 1), (y, -1))
    )
    active = peak = 0
    for _, delta in events:
        active += delta
        peak = max(peak, active)
    return peak


async def run(
    root: Path,
    r: Run,
    http: httpx.AsyncClient,
    p: Profile,
    timeout: float,
    save: Callable,
    width: int,
):
    graded = r.protocol == "parallel-agent-v1" or r.protocol in SCORED
    spans: dict[str, list[intervals.Span]] = {}

    async def direct(a):
        a.status = "running"
        a.fixture = digest(workloads.speed_request(a, "<fresh>"))
        save()
        result = await workloads.request(
            http, p, a, workloads.speed_request(a, workloads.marker(a.key)), timeout
        )
        workloads.score_speed(a, result)
        save()

    if not graded:
        r.warmup = Attempt(case="warmup", cap=32, cache="fresh")
        await direct(r.warmup)
        if r.warmup.status != "pass":
            return

    async def job(a):
        try:
            with intervals.observe(spans.setdefault(a.key, [])):
                if r.protocol == "application-single-v1":
                    # Give the existing single-reply grader one case. A shallow view
                    # shares the attempt and conflicts. The checkpoint still owns the full run.
                    view = r.model_copy(update={"attempts": [a]})
                    await single.run(root, view, http, p, timeout, save)
                elif graded:
                    await tasks.agent(root, r, p, timeout, save, only=a)
                else:
                    await direct(a)
        except (OSError, ValueError, KeyError):
            a.status = "error"
            a.error = "worker_setup"
            save()

    pending = iter(r.attempts)

    async def worker():
        for a in pending:
            await job(a)

    start = perf_counter()
    try:
        if r.protocol == "foreground-v1":
            for i in range(0, len(r.attempts), width):
                batch = r.attempts[i : i + width]
                async with asyncio.TaskGroup() as group:
                    for a in batch[:-1]:
                        group.create_task(job(a))
                    # Dispatch background streams first, without waiting for any output.
                    await asyncio.sleep(0)
                    group.create_task(job(batch[-1]))
        elif r.protocol in WIDTH_PROTOCOLS:
            for i in range(0, len(r.attempts), width):
                async with asyncio.TaskGroup() as group:
                    for a in r.attempts[i : i + width]:
                        group.create_task(job(a))
        else:
            async with asyncio.TaskGroup() as group:
                for _ in range(width):
                    group.create_task(worker())
    except ExceptionGroup:
        raise ValueError("parallel job failed") from None
    finally:
        r.duration_s = perf_counter() - start
        peak = annotate(r.attempts, spans, start)
        r.evidence["client_peak"] = peak
        if peak < width:
            r.conflicts.append("unconfirmed_overlap")
        if r.protocol == "foreground-v1":
            for a in r.attempts:
                if "foreground" in a.flags and (
                    a.metrics.get("peers_at_dispatch") != width - 1
                    or a.metrics.get("useful_s") is None
                ):
                    a.flags.append("unconfirmed_load")
                    if "unconfirmed_load" not in r.conflicts:
                        r.conflicts.append("unconfirmed_load")
        save()


def _scored_queue(r: Run) -> bool:
    # Failed answers and exhausted budgets consume real queue time. Missing execution
    # or a broken grader cannot establish a valid throughput measurement.
    if r.protocol in WIDTH_PROTOCOLS:
        expected = panel_fixtures(r.protocol.removesuffix("-v1"))
        if r.settings.get("concurrency") not in WIDTH_LIMITS[r.protocol.removesuffix("-v1")]:
            return False
    else:
        expected = tasks.SUITES[SCORED[r.protocol]]
    return (
        len(r.attempts) == len(expected)
        and {a.case for a in r.attempts} == set(expected)
        and all(
            a.status in ("pass", "fail")
            and a.error != "session_leak"
            and a.metrics.get("requests")
            and not {"over_cap", "unconfirmed_load"}.intersection(a.flags)
            for a in r.attempts
        )
    )


def valid_queue(r: Run):
    from .history import incidents

    if r.protocol in SCORED and r.settings.get("quality_budget") == quality_budget.VERSION:
        return bool(
            is_queue(r)
            and r.ended
            and r.duration_s
            and not r.interrupted
            and not r.conflicts
            and not incidents(r)
            and r.settings.get("purpose") != "validation"
            and r.evidence.get("client_peak") == r.settings["concurrency"]
            and _scored_queue(r)
        )
    return bool(
        r.attempts
        and r.duration_s
        and not r.interrupted
        and not r.conflicts
        and not incidents(r)
        and r.evidence.get("client_peak") == r.settings["concurrency"]
        and all(
            a.status == "pass"
            and a.metrics.get("requests")
            and a.metrics.get("input_tokens")
            and a.metrics.get("output_tokens")
            and not {
                "off_target",
                "unknown_fill",
                "missing_usage",
                "unexpected_reuse",
                "over_cap",
                "unconfirmed_load",
            }.intersection(a.flags)
            for a in r.attempts
        )
    )


def foreground_change(x: Run, y: Run):
    from .history import pair_issues

    if "openrouter" in (x.engine, y.engine):
        return "Hosted reference. Foreground timing is descriptive only."

    def events(r):
        return {
            (a.key, a.fixture, a.cap, a.target): a for a in r.attempts if "foreground" in a.flags
        }

    left, right = events(x), events(y)
    if not (
        valid_queue(x)
        and valid_queue(y)
        and len(left) == 4
        and left.keys() == right.keys()
        and all(
            not pair_issues(left[k], right[k])
            and left[k].metrics.get("useful_s")
            and right[k].metrics.get("useful_s")
            for k in left
        )
        and all(
            x.settings.get(k) == y.settings.get(k)
            for k in ("timing", "timeout_s", "usage", "purpose")
        )
    ):
        return "Foreground change unavailable. Check workload coverage, successful background jobs, limits and overlap."
    out = [
        "Foreground latency by matching event, including client queue time. Cache hits and server-side prefill overlap require separate evidence."
    ]
    for name in ("short", "tool"):
        keys = [key for key in left if key[0].startswith(name + ".")]
        if len(keys) == 2:
            a, b = (
                median(float(side[k].metrics["useful_s"] or 0) for k in keys)
                for side in (left, right)
            )
            out.append(f"{name} median A {a:.3f} s → B {b:.3f} s ({b / a:.2f}×).")
    return "\n\n".join(out)


def summary(r: Run):
    peak = r.evidence.get("client_peak")
    width = r.settings["concurrency"]
    passed = sum(a.status == "pass" for a in r.attempts)
    out = [
        "## Concurrent work",
        "",
        f"Scheduled C{width}. Peak overlapping HTTP requests {peak if peak is not None else 'unknown'}. Client intervals include queueing. Server execution overlap and prefill phase are unverified.",
    ]
    valid = valid_queue(r)
    if r.settings.get("purpose") == "validation" or any(
        "cache_unknown" in a.flags for a in r.attempts
    ):
        out.append("Exploratory only. Validation run or unverified cache state.")
    if not valid:
        out.append("Incomplete, conflicting or unsuccessful workload. Exclude from rankings.")
    elif r.protocol in SCORED:
        out.append(
            f"{passed}/{len(r.attempts)} passed. Throughput includes time spent on failures."
        )
    if r.protocol == "foreground-v1":
        for case in ("short", "tool"):
            values = [
                v
                for a in r.attempts
                if a.case == case
                and a.status == "pass"
                and (v := a.metrics.get("useful_s")) is not None
            ]
            if values:
                out.append(
                    f"{case} median time to useful event {median(values):.3f} s (n={len(values)})."
                )
    elif r.duration_s:
        if (r.protocol == "parallel-agent-v1" or r.protocol in SCORED) and (
            valid or not r.settings.get("quality_budget")
        ):
            out.append(
                f"{passed * 3600 / r.duration_s:.2f} validated tasks/hour including failed attempts."
            )
        elif valid and all(a.metrics.get("output_tokens") for a in r.attempts):
            out.append(
                f"{sum(a.metrics.get('output_tokens') or 0 for a in r.attempts) / r.duration_s:.2f} generated tokens/s over the full queue."
            )
    durations = [
        v
        for a in r.attempts
        if (v := a.metrics.get("validated_s", a.metrics.get("elapsed_s"))) is not None
    ]
    if durations:
        out.append(
            f"Job duration median {median(durations):.3f} s, slowest {max(durations):.3f} s (n={len(durations)})."
        )
    out += [
        "",
        "| Job | First dispatch s | Last completion s | Overlap s |",
        "|---|---:|---:|---:|",
    ]
    for a in r.attempts:
        row = [
            f"{v:.3f}" if (v := a.metrics.get(k)) is not None else "—"
            for k in ("first_request_s", "last_request_s", "client_overlap_s")
        ]
        out.append("| " + a.key + " | " + " | ".join(row) + " |")
    return "\n\n".join(out[:3]) + "\n" + "\n".join(out[3:])
