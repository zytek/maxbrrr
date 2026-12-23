"""Interleave real Pi sessions, including an unrelated turn before resumption."""

import os
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path

from .config import Profile
from .domain import Attempt, Run, digest
from .pi import run_pi
from .workloads import marker

STEPS = {
    "read-a": "Read release.txt exactly once using the read tool. Remember its release code. Reply with the code only.",
    "read-b": "Read release.txt exactly once using the read tool. Remember its release code. Reply with the code only.",
    "compete-b": "Without tools, count the lines starting with '# module' below. Reply only with the number.\n"
    + "".join(f"# module {i}: disabled\n" for i in range(128)),
    "resume-a": "Without tools, return only the exact original release code you read.",
    "resume-b": "Without tools, return only the exact original release code you read.",
}


def plan():
    return [
        Attempt(case=k, fixture=digest([k, v]), cache="fresh" if k.startswith("read") else "resume")
        for k, v in STEPS.items()
    ]


async def run(root: Path, r: Run, p: Profile, timeout: float, save: Callable):
    parent = root / ".local/tasks" / r.id
    parent.mkdir(parents=True, mode=0o700)
    values = {s: secrets.token_hex(8) for s in ("a", "b")}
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
        a.cap = min(16384, ctx // 4)
        work = parent / s
        prompt = STEPS[a.case]
        if step == "read":
            work.mkdir()
            (work / "release.txt").write_text(values[s] + "\n")
            prompt = f"Trial {marker()}.\n" + prompt
        result = await run_pi(
            work,
            prompt,
            url=p.url,
            model=p.model,
            context=ctx,
            reasoning=p.reasoning,
            timeout=timeout,
            api_key=os.getenv("SPARK_EVAL_API_KEY"),
            sampling=dict(p.sampling),
            persist=True,
            forbidden=values["b" if s == "a" else "a"],
        )
        a.request_hash = result.request_hash
        a.finish = result.finish
        a.metrics = result.metrics
        n, t = a.metrics.get("output_tokens"), a.metrics.get("elapsed_s")
        a.metrics["agent_tps"] = n / t if n and t else None
        (parent / (a.case + ".trace")).write_bytes(result.trace)
        if result.error:
            a.error = result.error
            a.status = "fail" if a.error == "session_leak" else "error"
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
    if all(a.status == "pass" for a in r.attempts):
        for s in values:
            shutil.rmtree(parent / s)
