"""Frozen speed-v1 inputs and scripted, deterministic tool checks."""

import asyncio
import json
from collections.abc import Callable
from time import perf_counter

import httpx

from . import openrouter, quality_budget, replay
from .config import Profile
from .domain import Attempt, Run, digest
from .stream import Response, stream

MATRIX = [
    ("short", 512, 512, 3),
    ("edit", 8192, 512, 2),
    ("analysis", 32768, 512, 1),
    ("followup", 32768, 512, 2),
    ("tool", 2048, 256, 2),
]
TASKS = {
    "warmup": "Reply with READY.",
    "recovery": "Reply with exactly the word READY without any punctuation or explanation.",
    "short": "Write a comprehensive pytest suite covering every function above. Output Python only.",
    "edit": "Rewrite the first 60 functions as typed Python with docstrings. Output only code.",
    "analysis": "Analyze the design, boundary conditions and maintainability of this module in detail.",
    "followup": "Give a detailed refactoring plan for the first half of the module.",
    "second": "Write the full pytest integration suite for the final 40 functions.",
    "tool": "Call read_file exactly once to inspect {path}. Do not answer in prose.",
}


def tool(name: str, arg: str) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": "Access the fixture",
                "parameters": {
                    "type": "object",
                    "properties": {arg: {"type": "string"}},
                    "required": [arg],
                    "additionalProperties": False,
                },
            },
        }
    ]


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate argument")
    return result


def exact_call(reply: Response, name: str, args: dict) -> bool:
    try:
        if len(reply.calls) != 1:
            return False
        call = reply.calls[0]
        return (
            bool(call.get("id"))
            and call.get("type") == "function"
            and call["function"]["name"] == name
            and json.loads(call["function"]["arguments"], object_pairs_hook=_unique) == args
        )
    except (ValueError, TypeError, KeyError, RecursionError):
        return False


def speed_plan() -> list[Attempt]:
    return [
        Attempt(
            case=case,
            trial=i,
            target=target,
            cap=cap,
            cache="reuse" if case == "followup" else "fresh",
        )
        for case, target, cap, count in MATRIX
        for i in range(1, count + 1)
    ]


def speed_request(a: Attempt, marker: str) -> dict:
    # Each row is approximately 19 tokens with a Qwen-style digit tokenizer.
    overhead = 200 if a.case == "tool" else 68
    rows = max(0, ((a.target or 0) - overhead) // 19)
    code = "".join(f"def item_{n:06}(x): return x + {(n * 37) % 900 + 100}\n" for n in range(rows))
    question = TASKS["second" if a.case == "followup" and a.trial == 2 else a.case]
    prompt = f"# trial {marker}\n" + code + question.format(path=f"module_{a.trial}.py")
    req: dict = {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": a.cap,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if a.case == "tool":
        req["tools"] = tool("read_file", "path")
    return req


def marker(key: str) -> str:
    value = int(replay.challenge("marker-" + key, 16), 16) % 10**16
    return " ".join(f"{value:016d}")


def _probe_shape(case: str, reply: Response) -> str:
    """Describe the response schema without keeping generated strings or synthetic secrets."""
    if reply.finish == "length":
        return "length"
    if case.startswith("resume-"):
        return "unexpected_tool" if reply.calls else "text" if reply.finish == "stop" else "finish"
    if not reply.calls:
        return "no_call"
    if len(reply.calls) > 1:
        return "multiple_calls"
    if reply.finish not in ("stop", "tool_calls"):
        return "finish"
    name, arg = ("read_file", "path") if case.startswith("read-") else ("write_file", "content")
    try:
        call = reply.calls[0]
        if not call.get("id") or call.get("type") != "function":
            return "envelope"
        if call["function"]["name"] != name:
            return "wrong_tool"
        args = json.loads(call["function"]["arguments"], object_pairs_hook=_unique)
        if not isinstance(args, dict) or set(args) != {arg} or not isinstance(args[arg], str):
            return "arguments"
        return "one_string"
    except (ValueError, KeyError, TypeError, RecursionError, AttributeError):
        return "malformed"


async def request(
    http: httpx.AsyncClient,
    p: Profile,
    a: Attempt,
    body: dict,
    timeout: float,
    *,
    cancel_after_payload: bool = False,
) -> Response:
    payload = {**body, "model": p.model, "stream": True, "stream_options": {"include_usage": True}}
    quality_budget.apply_direct(payload)
    quality_budget.wire_budget(payload, p.engine)
    receipt = openrouter.Receipt(p.openrouter) if p.openrouter else None
    if p.openrouter:
        payload = p.openrouter.payload(payload)
    req = http.build_request("POST", p.url + "/chat/completions", json=payload)
    import hashlib

    a.request_hash = hashlib.sha256(req.content).hexdigest()
    start = perf_counter()
    try:
        async with asyncio.timeout(timeout):
            result = await stream(
                http,
                str(req.url),
                payload,
                cancel_after_payload=cancel_after_payload,
                receipt=receipt,
            )
    except TimeoutError:
        result = Response(error="timeout", metrics={"elapsed_s": perf_counter() - start})
    if excess := quality_budget.reasoning_excess(payload, result.metrics):
        result.metrics["max_reply_reasoning_excess"] = excess
    if not result.error and quality_budget.direct_overrun(payload, result.metrics):
        result.error = "over_cap"
    if receipt:
        result.metrics.update(openrouter.accounting([receipt]))
        # The gateway may buffer and transform upstream events.
        result.metrics.update(decode_tps=None, server_tps=None)
    if not result.error and a.case in (
        "read-a",
        "read-b",
        "edit-a",
        "edit-b",
        "resume-a",
        "resume-b",
    ):
        a.outcomes["probe_shape_v1"] = _probe_shape(a.case, result)
    a.metrics = result.metrics
    a.finish = result.finish
    a.error = result.error
    if result.error:
        a.status = "error"
    return result


def score_speed(a: Attempt, r: Response) -> None:
    if r.error:
        return
    a.status = "pass"
    if a.case == "tool":
        a.checks["valid_call"] = exact_call(
            r, "read_file", {"path": f"module_{a.trial}.py"}
        ) and r.finish in ("tool_calls", "stop")
    else:
        a.checks["text"] = bool(r.text.strip()) and not r.calls and r.finish in ("length", "stop")
    a.checks["thinking_off"] = not r.reasoning and not a.metrics.get("reasoning_tokens")
    if not all(a.checks.values()):
        a.status = "fail"
        a.error = "invalid_response"
    count = a.metrics.get("input_tokens")
    if count is None:
        a.flags.append("unknown_fill")
    elif a.target and abs(count - a.target) > a.target * 0.2:
        a.flags.append("off_target")
    if a.metrics.get("output_tokens") is None:
        a.flags.append("missing_usage")
    elif a.cap and (a.metrics["output_tokens"] or 0) > a.cap:
        a.flags.append("over_cap")
    if a.metrics.get("decode_tps") is None and a.case != "tool":
        a.flags.append("unverified_decode")
    cache_flags(a)


def cache_flags(a: Attempt):
    count = a.metrics.get("input_tokens")
    if a.metrics.get("cached_tokens") is None:
        a.flags.append("cache_unknown")
    elif a.cache == "reuse" and not a.metrics.get("cached_tokens"):
        a.flags.append("no_reuse")
    elif a.cache == "reuse" and count and (a.metrics.get("cached_tokens") or 0) < count * 0.8:
        a.flags.append("partial_reuse")
    elif a.cache == "fresh" and count and (a.metrics.get("cached_tokens") or 0) > count * 0.2:
        a.flags.append("unexpected_reuse")


async def speed(run: Run, http: httpx.AsyncClient, p: Profile, timeout: float, save: Callable):
    run.warmup = Attempt(case="warmup", cap=32, cache="fresh")
    shared = marker("shared")
    start = None
    try:
        for a in [run.warmup, *run.attempts]:
            a.status = "running"
            a.fixture = digest(speed_request(a, "<fresh>"))
            prefix = shared if a.case in ("analysis", "followup") else marker(a.key)
            save()
            if a is not run.warmup and start is None:
                start = perf_counter()
            r = await request(http, p, a, speed_request(a, prefix), timeout)
            score_speed(a, r)
            if a.case == "followup" and any(
                x.status != "pass" for x in run.attempts if x.case == "analysis"
            ):
                a.flags.append("failed_prefix")
            save()
            if a is run.warmup and a.status != "pass":
                break
    finally:
        if start is not None:
            run.duration_s = perf_counter() - start


def probe_plan() -> list[Attempt]:
    return [
        Attempt(case=f"{step}-{session}", cache=cache, cap=2048)
        for step, cache in (("read", "fresh"), ("edit", "reuse"), ("resume", "resume"))
        for session in ("a", "b")
    ]


async def probe(run: Run, http: httpx.AsyncClient, p: Profile, timeout: float, save: Callable):
    sessions: dict[str, list] = {}
    values = {s: replay.challenge("probe-" + s, 6) for s in ("a", "b")}
    paths = {s: f"src/{s}.txt" for s in values}
    for a in run.attempts:
        step, s = a.case.split("-")
        msgs = sessions.setdefault(s, [])
        name, arg = ("read_file", "path") if step == "read" else ("write_file", "content")
        value = values[s]
        expected = paths[s] if step == "read" else "release=" + value
        if step == "read":
            prompt = f"Trial {marker(a.key)}. Repository contains src/a.txt and src/b.txt. Read the release code for module {s} using read_file exactly once."
        elif step == "edit":
            prompt = "Call write_file exactly once with content release=CODE replacing CODE with the exact code just read."
        else:
            prompt = "Return just the original release code from read_file without any other text."
        msgs.append({"role": "user", "content": prompt})
        body = {
            "messages": msgs,
            "max_tokens": a.cap,
            **p.sampling,
            "chat_template_kwargs": {"enable_thinking": p.reasoning != "off"},
        }
        if p.reasoning != "off":
            body["reasoning_effort"] = p.reasoning
        if step != "resume":
            body["tools"] = tool(name, arg)
        a.fixture = digest(
            [
                "probe-v1",
                a.case,
                prompt if step != "read" else prompt.split(". ", 1)[1],
                body.get("tools"),
            ]
        )
        if any(
            x.case.endswith("-" + s) and x.status != "pass"
            for x in run.attempts[: run.attempts.index(a)]
        ):
            a.status = "error"
            a.error = "missing_prerequisite"
            continue
        a.status = "running"
        save()
        r = await request(http, p, a, body, timeout)
        if not r.error:
            a.status = "pass"
            if p.reasoning == "off" and (r.reasoning or a.metrics.get("reasoning_tokens")):
                a.flags.append("reasoning_mismatch")
                if "reasoning" not in run.conflicts:
                    run.conflicts.append("reasoning")
            a.checks["isolated"] = values["b" if s == "a" else "a"] not in (
                r.text + r.reasoning + json.dumps(r.calls)
            )
            a.checks["correct"] = (
                (r.text.strip() == value and not r.calls and r.finish == "stop")
                if step == "resume"
                else (exact_call(r, name, {arg: expected}) and r.finish in ("stop", "tool_calls"))
            )
            if not all(a.checks.values()):
                a.status = "fail"
                a.error = "invalid_response" if a.checks["isolated"] else "session_leak"
            elif step != "resume":
                msgs.extend(
                    [
                        {"role": "assistant", "content": r.text or None, "tool_calls": r.calls},
                        {
                            "role": "tool",
                            "tool_call_id": r.calls[0]["id"],
                            "content": value if step == "read" else "saved",
                        },
                    ]
                )
        save()


def sent_probes(run: Run) -> list[Attempt]:
    """Mirror workloads.probe's independent prerequisite chains for sessions A and B."""
    results = run.evidence.get("probe_results")
    if not isinstance(results, str) or not results:
        raise ValueError("Missing preflight results.")
    sent = []
    failed = set()
    passes = 0
    for probe, result in zip(probe_plan(), results.split(", "), strict=True):
        name, _, outcome = result.partition(" ")
        session = probe.case.split("-")[1]
        if name != probe.case:
            raise ValueError("Unexpected preflight order.")
        if session in failed:
            if outcome != "missing_prerequisite":
                raise ValueError("Expected a skipped probe.")
            continue
        if outcome == "invalid_response":
            failed.add(session)
        elif outcome == "pass":
            passes += 1
        else:
            raise ValueError("Unexpected preflight outcome.")
        sent.append(probe)
    if (
        type(run.evidence.get("probe_passes")) is not int
        or run.evidence.get("probe_passes") != passes
    ):
        raise ValueError("Preflight counts disagree.")
    return sent
