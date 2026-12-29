"""Interleave real Pi sessions, including an unrelated turn before resumption."""

import shutil
from collections.abc import Callable
from pathlib import Path

from . import replay
from .config import Profile
from .domain import Attempt, Run, digest
from .pi import record_error, run_pi
from .workloads import marker

STEPS = {
    "read-a": "Read release.txt exactly once using the read tool. Remember its release code. Reply with the code only.",
    "read-b": "Read release.txt exactly once using the read tool. Remember its release code. Reply with the code only.",
    "compete-b": "Without tools, count the lines starting with '# module' below. Reply only with the number.\n"
    + "".join(f"# module {i}: disabled\n" for i in range(128)),
    "resume-a": "Without tools, return only the exact original release code you read.",
    "resume-b": "Without tools, return only the exact original release code you read.",
}


def prompt_for(case: str, padding: int):
    prompt = STEPS[case]
    if case == "compete-b" and padding:
        prompt += "".join(
            f"def item_{n:06}(x): return x + {(n * 37) % 900 + 100}\n"
            for n in range(padding * 1024 // 19)
        )
    return prompt


def verified_compaction(attempts: list[Attempt]) -> bool:
    # Pi may compact at settlement of the padded turn or before the next reply.
    return any(
        a.status == "pass"
        and (
            (a.case == "compete-b" and a.metrics.get("threshold_after_answer"))
            or (a.case == "resume-b" and a.metrics.get("threshold_before_answer"))
        )
        for a in attempts
    )


def plan(padding: int = 0):
    return [
        Attempt(
            case=k,
            fixture=digest([k, prompt_for(k, padding)]),
            cache="fresh" if k.startswith("read") else "resume",
        )
        for k in STEPS
    ]


async def run(root: Path, r: Run, p: Profile, timeout: float, save: Callable):
    parent = root / ".local/tasks" / r.id
    parent.mkdir(parents=True, mode=0o700)
    values = {s: replay.challenge("session-" + s, 8) for s in ("a", "b")}
    ready = set()
    for a in r.attempts:
        step, s = a.case.split("-")
        a.status = "running"
        save()
        ctx = r.evidence.get("context") or p.context
        if type(ctx) is not int or (step != "read" and s not in ready):
            a.status = "error"
            a.error = "unknown_context" if type(ctx) is not int else "missing_prerequisite"
            continue
        a.cap = int(str(r.settings.get("pi_output_limit", min(16384, ctx // 4))))
        work = parent / s
        padding = r.settings.get("padding_k")
        prompt = prompt_for(a.case, padding if type(padding) is int else 0)
        threshold = r.settings.get("compact_at")
        if step == "read":
            work.mkdir()
            (work / "release.txt").write_text(values[s] + "\n")
            prompt = f"Trial {marker(a.key)}.\n" + prompt
        result = await run_pi(
            work,
            prompt,
            url=p.url,
            model=p.model,
            context=ctx,
            reasoning=p.reasoning,
            unified="quality_budget" in r.settings,
            timeout=timeout,
            api_key=p.api_key(),
            route=p.openrouter,
            engine=p.engine,
            sampling=dict(p.sampling),
            persist=True,
            compact_at=threshold if type(threshold) is int else None,
            forbidden=values["b" if s == "a" else "a"],
        )
        a.request_hash = result.request_hash
        if initial := getattr(result, "initial_request_hash", None):
            a.outcomes["initial_request_hash"] = initial
        a.finish = result.finish
        a.metrics = result.metrics
        n, t = a.metrics.get("output_tokens"), a.metrics.get("elapsed_s")
        a.metrics["agent_tps"] = n / t if n and t else None
        (parent / (a.case + ".trace")).write_bytes(result.trace)
        if result.error:
            record_error(r, a, result.error)
            continue
        if p.reasoning == "off" and (
            a.metrics.get("reasoning_tokens") or a.metrics.get("first_reasoning_s") is not None
        ):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        other = values["b" if s == "a" else "a"]
        a.checks = {
            "answer": result.text.strip() == ("128" if step == "compete" else values[s]),
            "isolated": other not in result.text and other.encode() not in result.trace,
            "tools": a.metrics.get("tool_calls") == int(step == "read")
            and not a.metrics.get("tool_errors")
            and (step != "read" or a.metrics.get("read_calls") == 1),
        }
        a.status = "pass" if all(a.checks.values()) else "fail"
        if a.status == "fail":
            a.error = "session_leak" if not a.checks["isolated"] else "session_check"
        elif step == "read":
            ready.add(s)
        save()
    if r.settings.get("compact_at") and not verified_compaction(r.attempts):
        r.conflicts.append("compaction_unobserved")
    if all(a.status == "pass" for a in r.attempts):
        for s in values:
            shutil.rmtree(parent / s)
