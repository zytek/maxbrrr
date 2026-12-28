"""Optional stability-v1 soak on an already warm endpoint."""

import asyncio
from collections.abc import Callable
from statistics import median
from time import perf_counter

import httpx

from . import inventory
from .config import Profile
from .domain import Attempt, Run, digest
from .workloads import marker, request, score_speed, speed_request

# Each trial replaces both concurrent sessions. Only the tool filename varies by trial.
_CYCLE = (
    ("cancel", 512, 512),
    ("recovery", None, 16),
    ("short", 512, 128),
    ("edit", 8192, 128),
    ("tool", 2048, 128),
)


async def stability(
    run: Run, http: httpx.AsyncClient, p: Profile, timeout: float, save: Callable, seconds: float
):
    run.settings["recovery_prompt"] = "ready-v2"
    start = perf_counter()

    async def send(a: Attempt, cancelled_at: float | None = None):
        source = "short" if a.case == "cancel" else a.case
        template = a.model_copy(update={"case": source})
        a.fixture = digest(speed_request(template, "<fresh>"))
        body = speed_request(template, marker(a.key))
        a.status = "running"
        save()
        dispatched = perf_counter() - start
        try:
            reply = await request(
                http, p, a, body, timeout, cancel_after_payload=a.case == "cancel"
            )
        finally:
            completed = perf_counter() - start
            a.metrics.update(dispatch_s=dispatched, completed_s=completed)
            a.metrics.setdefault("elapsed_s", completed - dispatched)
        if a.case == "cancel" and not reply.error:
            a.status = "pass"
            a.checks["client_cancel"] = reply.finish == "client_cancel"
            if reply.finish != "client_cancel":
                a.status, a.error = "fail", "finished_before_cancel"
        elif a.case != "cancel":
            score_speed(a, reply)
            if a.case == "recovery" and not reply.error:
                a.checks["ready"] = reply.text.strip() == "READY" and reply.finish == "stop"
                if not a.checks["ready"]:
                    a.status, a.error = "fail", "invalid_recovery"
                if a.status == "pass" and cancelled_at is not None:
                    a.metrics["recovery_s"] = completed - cancelled_at
        save()
        return dispatched, completed

    trial = 0
    budget = asyncio.timeout(seconds)
    try:
        async with budget:
            while True:
                then = perf_counter()
                trial += 1
                cycle = [
                    Attempt(case=name, trial=trial, cache="fresh", target=target, cap=cap)
                    for name, target, cap in _CYCLE
                ]
                run.attempts.extend(cycle)
                cancel, recovery, short, edit, tool = cycle
                _, closed = await send(cancel)
                await send(recovery, closed if cancel.status == "pass" else None)
                async with asyncio.TaskGroup() as group:
                    left = group.create_task(send(short))
                    right = group.create_task(send(edit))
                starts, ends = zip(left.result(), right.result(), strict=True)
                for a in (short, edit):
                    a.metrics["client_overlap_s"] = max(0, min(ends) - max(starts))
                await send(tool)
                # Avoid flooding a failing endpoint or starting a likely partial cycle.
                elapsed = perf_counter() - then
                pause = max(0, 1 - elapsed)
                if seconds - (perf_counter() - start) <= pause + elapsed * 1.1:
                    break
                await asyncio.sleep(pause)
    except TimeoutError:
        if not budget.expired():
            raise
        for a in run.attempts:
            if a.status in ("pending", "running"):
                a.status, a.error = "interrupted", "budget_exhausted"
        save()
    finally:
        run.duration_s = perf_counter() - start
    if _memory_keys(run):
        rows = inventory.probe(
            "nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"
        ).splitlines()
        if len(rows) == len(_memory_keys(run)):
            for i, row in enumerate(rows):
                run.machine[f"end_gpu_{i}_memory.free"] = inventory.numeric(row.strip())


def _memory_keys(r: Run):
    return [k for k in r.machine if k.startswith("gpu_") and k.endswith("_memory.free")]


def summary(r: Run) -> str:
    """Summarize the two concurrent cases separately, matching before taking medians."""
    from .history import fmt, pair_issues

    cancels = sum(a.case == "cancel" and a.status == "pass" for a in r.attempts)
    recovered = [v for a in r.attempts if (v := a.metrics.get("recovery_s")) is not None]
    memory = (
        ", ".join(
            f"GPU {key.split('_')[1]} {fmt(r.machine[key])} → {fmt(r.machine.get('end_' + key))}"
            for key in _memory_keys(r)
        )
        or f"{fmt(r.machine.get('memory.free'))} → {fmt(r.machine.get('end_memory_free_mib'))}"
    )
    errors = sum(a.status in ("fail", "error") for a in r.attempts)
    incomplete = sum(a.status in ("pending", "running", "interrupted") for a in r.attempts)
    out = [
        "## Stability",
        "",
        (
            f"Intentional client cancellations {cancels} · verified recoveries {len(recovered)} · "
            f"outstanding {cancels - len(recovered)}. Median recovery time from close to READY "
            f"{fmt(median(recovered) if recovered else None)} s."
        ),
        "",
        (
            f"Unexpected failures {errors} · incomplete requests {incomplete}. "
            f"Local GPU free memory (MiB) {memory}."
        ),
        "",
        (
            "Early → late halves of concurrent trials, omitting any middle trial. "
            "Medians use comparable successes with client overlap. Rates are per request."
        ),
        "",
        "| Case | Failures / trials | Pairs | TTFT s | Wall s | End-to-end tok/s |",
        "|---|---|---:|---|---|---|",
    ]
    for case in ("short", "edit"):
        trials = [a for a in r.attempts if a.case == case and a.status in ("pass", "fail", "error")]
        n = len(trials) // 2
        early, late = trials[:n], trials[len(trials) - n :]
        pairs = [
            (a, b)
            for a, b in zip(early, late, strict=True)
            if a.status == b.status == "pass"
            and a.fixture == b.fixture
            and not pair_issues(a, b)
            and a.metrics.get("client_overlap_s")
            and b.metrics.get("client_overlap_s")
        ]
        counts = " → ".join(
            f"{sum(a.status in ('fail', 'error') for a in half)}/{n}" for half in (early, late)
        )
        row = [case, counts if n else "—", str(len(pairs))]
        for key in ("ttft_s", "elapsed_s", "e2e_tps"):
            values = [(a.metrics.get(key), b.metrics.get(key)) for a, b in pairs]
            row.append(
                " → ".join(fmt(median(side)) for side in zip(*values, strict=True))
                if values and all(x is not None and y is not None for x, y in values)
                else "—"
            )
        out.append("| " + " | ".join(row) + " |")
    return "\n".join(out) + "\n"
