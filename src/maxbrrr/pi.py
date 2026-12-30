"""Controlled Pi sessions. The answer and trace must remain private."""

import asyncio
import hashlib
import json
import posixpath
import re
import socket
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from . import _pi_child, harness, intervals, openrouter, phases, sandbox
from .domain import Attempt, Run

_MAX_REQUESTS = 64
_TOOLS = ("read", "bash", "edit", "write")
_SAMPLING = {
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "presence_penalty",
    "frequency_penalty",
    "seed",
}
Metrics = dict[str, int | float | None]


@dataclass(frozen=True)
class PiResult:
    error: str | None
    metrics: Metrics
    text: str
    trace: bytes
    request_hash: str | None = None
    finish: str | None = None
    initial_request_hash: str | None = None


class _RequestLimit(Exception):
    pass


def _provider(context: int, cap: int) -> dict:
    return {
        "api": "openai-completions",
        "apiKey": "placeholder",
        "models": [
            {
                "id": "controlled",
                "contextWindow": context,
                "maxTokens": cap,
                "reasoning": True,
                "thinkingLevelMap": {"xhigh": "xhigh"},
                "compat": {
                    "maxTokensField": "max_tokens",
                    "supportsStore": False,
                    "supportsReasoningEffort": True,
                },
            }
        ],
    }


def _request(raw: bytes, fixed: dict, *, hosted: bool = False) -> dict:
    """The socket is visible to tools. Rebuild text-only requests on the trusted side."""
    body = json.loads(raw)
    if body["model"] != "controlled" or body["stream"] is not True:
        raise ValueError
    if body.get("reasoning_effort") != fixed.get("reasoning_effort"):
        raise ValueError
    request = fixed.copy()
    # Pi may shrink its requested allowance to fit a summary. It cannot raise
    # the operator's limit, change the destination, or override sampling.
    if (
        not body.get("tools")
        and type(body.get("max_tokens")) is int
        and "max_tokens" in fixed
        and 0 < body["max_tokens"] < fixed["max_tokens"]
    ):
        request["max_tokens"] = body["max_tokens"]
        if "thinking_budget_tokens" in fixed:
            # Leave at least a quarter of a reduced compaction reply for non-reasoning output.
            request["thinking_budget_tokens"] = min(
                fixed["thinking_budget_tokens"], body["max_tokens"] * 3 // 4
            )
    messages = body["messages"]
    if not isinstance(messages, list) or not messages:
        raise ValueError
    for msg in messages:
        if msg["role"] not in ("system", "user", "assistant", "tool"):
            raise ValueError
        if set(msg) - {
            "role",
            "content",
            "tool_calls",
            "tool_call_id",
            "reasoning_content",
            "reasoning",
            "reasoning_details",
            "name",
        }:
            raise ValueError
        # Pi mirrors the provider's reasoning field on subsequent tool turns.
        reasoning_keys = {"reasoning", "reasoning_content", "reasoning_details"}.intersection(msg)
        if reasoning_keys and (msg["role"] != "assistant" or len(reasoning_keys) != 1):
            raise ValueError
        if "reasoning_details" in msg:
            # OpenRouter's text-only reasoning blocks are echoed after tool calls.
            details = msg["reasoning_details"]
            if not hosted or not isinstance(details, list) or not details:
                raise ValueError
            for part in details:
                if (
                    not isinstance(part, dict)
                    or set(part) != {"type", "text", "format", "index"}
                    or part["type"] != "reasoning.text"
                    or not isinstance(part["text"], str)
                    or not isinstance(part["format"], str)
                    or type(part["index"]) is not int
                    or part["index"] < 0
                ):
                    raise ValueError
        for key in ("tool_call_id", "reasoning_content", "reasoning", "name"):
            if key in msg and not isinstance(msg[key], str):
                raise ValueError
        for call in msg.get("tool_calls", []):
            if (
                set(call) != {"id", "type", "function"}
                or call["type"] != "function"
                or not isinstance(call["id"], str)
                or set(call["function"]) != {"name", "arguments"}
                or not all(isinstance(v, str) for v in call["function"].values())
            ):
                raise ValueError
        content = msg.get("content")
        if content is None and not msg.get("tool_calls"):
            raise ValueError
        if isinstance(content, list):
            if any(
                set(p) != {"type", "text"} or p["type"] != "text" or not isinstance(p["text"], str)
                for p in content
            ):
                raise ValueError
        elif content is not None and not isinstance(content, str):
            raise ValueError
    request["messages"] = messages
    if tools := body.get("tools"):
        for tool in tools:
            fn = tool["function"]
            if (
                set(tool) != {"type", "function"}
                or tool["type"] != "function"
                or set(fn) != {"name", "description", "parameters"}
                or not isinstance(fn["description"], str)
                or not isinstance(fn["parameters"], dict)
            ):
                raise ValueError
        if sorted(t["function"]["name"] for t in tools) != sorted(_TOOLS):
            raise ValueError
        request["tools"] = tools
    return request


def record_error(r: Run, a: Attempt, error: str):
    """Exhausting a declared task budget counts as a failed attempt."""
    if error in ("pi_model_mismatch", "pi_over_cap") and error not in r.conflicts:
        r.conflicts.append(error)
    a.error = error
    a.status = (
        "fail"
        if error in ("session_leak", "pi_timeout", "pi_length", "pi_request_limit")
        else "error"
    )


async def _validate_response(
    blocks,
    request: dict,
    forbidden: str | None,
    missing: set[str] | None = None,
    *,
    start: float = 0,
    payloads: list[phases.Payload] | None = None,
    receipt: openrouter.Receipt | None = None,
    peaks: dict[str, int] | None = None,
) -> str | None:
    """Check each response, including compactions with smaller output budgets."""
    from . import quality_budget
    from .stream import _events, _Failure, _Stream

    state = _Stream(receipt)
    tails: dict[str, str] = {}

    def leaked(key: str, fragment: str | None):
        if not forbidden or not fragment:
            return False
        combined = tails.get(key, "") + fragment
        tails[key] = combined[-len(forbidden) :]
        return forbidden in combined

    try:
        async for raw, arrival, _ in _events(blocks, start):
            if raw.strip() == "[DONE]":
                state.discard_stale_counts()
                if peaks is not None:
                    if excess := quality_budget.reasoning_excess(request, state.counts):
                        peaks["reasoning_excess"] = max(excess, peaks.get("reasoning_excess", 0))
                    for key in ("output_tokens", "reasoning_tokens"):
                        count = state.counts[key]
                        if count is not None:
                            peaks[key] = max(peaks.get(key, 0), count)
                if missing is not None:
                    for key in (
                        "input_tokens",
                        "output_tokens",
                        "cached_tokens",
                        "reasoning_tokens",
                    ):
                        if state.counts[key] is None:
                            missing.add(key)
                if payloads is not None and state.result.finish:
                    payloads.append(state.phase)
                return None if state.result.finish else "pi_missing_finish"
            event = json.loads(raw)
            state.event(event, arrival, request["model"])
            if quality_budget.exceeds_reply(request, state.counts):
                return "pi_over_cap"
            if forbidden:
                for choice in event.get("choices", []):
                    delta = choice.get("delta") or {}
                    for key in ("content", "reasoning", "reasoning_content"):
                        if leaked(key, delta.get(key)):
                            return "session_leak"
                    # The stream validated the blocks and checked that aliases agree.
                    # Scan both the details alone and turns that switch representation.
                    details = "".join(p["text"] for p in delta.get("reasoning_details") or [])
                    reasoning = details or delta.get("reasoning") or delta.get("reasoning_content")
                    if leaked("reasoning_details", details) or leaked("all_reasoning", reasoning):
                        return "session_leak"
                    for call in delta.get("tool_calls") or []:
                        for key in ("name", "arguments"):
                            value = (call.get("function") or {}).get(key)
                            if leaked(f"{call.get('index', 0)}-{key}", value):
                                return "session_leak"
    except _Failure as exc:
        return "pi_" + str(exc)
    except (ValueError, TypeError, AttributeError, RecursionError, OverflowError):
        return "pi_malformed"
    return "pi_disconnect"


async def _forward(response: httpx.Response, writer: asyncio.StreamWriter):
    from .stream import _Failure

    size = 0
    async for block in response.aiter_bytes():
        size += len(block)
        if size > 16 * 1024**2:
            raise _Failure("truncated")
        writer.write(b"%x\r\n" % len(block) + block + b"\r\n")
        yield block
        await writer.drain()


@dataclass
class _Coverage:
    engine: str = "generic"
    validated: int = 0
    route: openrouter.Route | None = None
    receipts: list[openrouter.Receipt] = field(default_factory=list)
    peaks: dict[str, int] = field(default_factory=dict)
    requested: dict[int, int] = field(default_factory=dict)
    payloads: list[phases.Payload] = field(default_factory=list)
    treatment: harness.Treatment = field(default_factory=harness.Treatment)
    missing: set[str] = field(default_factory=set)


async def _bridge(
    listener: socket.socket,
    http: httpx.AsyncClient,
    url: str,
    fixed: dict,
    coverage: _Coverage,
    forbidden: str | None = None,
):
    """Serve one request at a time. Never forward a path, headers, redirects or error body."""
    loop = asyncio.get_running_loop()
    while True:
        conn, _ = await loop.sock_accept(listener)
        reader, writer = await asyncio.open_unix_connection(sock=conn)
        started = False
        try:
            n = int.from_bytes(await reader.readexactly(4), "big")
            if n > 8 * 1024**2:
                raise ValueError
            data = _request(await reader.readexactly(n), fixed, hosted=coverage.route is not None)
            from . import quality_budget

            modified = coverage.treatment.apply(data)
            if "thinking_budget_tokens" in data:
                coverage.requested[coverage.validated + 1] = data["thinking_budget_tokens"]
            quality_budget.wire_budget(data, coverage.engine)
            receipt = None
            if coverage.route:
                data = coverage.route.payload(data)
                receipt = openrouter.Receipt(coverage.route)
                coverage.receipts.append(receipt)
            started_at = time.perf_counter()
            async with intervals.post(http, url + "/chat/completions", data) as response:
                response.raise_for_status()
                started = True
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                    b"Connection: close\r\nTransfer-Encoding: chunked\r\n\r\n"
                )
                if error := await _validate_response(
                    _forward(response, writer),
                    data,
                    forbidden,
                    coverage.missing,
                    start=started_at,
                    payloads=coverage.payloads,
                    receipt=receipt,
                    peaks=coverage.peaks,
                ):
                    return error
                coverage.validated += 1
                if modified:
                    coverage.treatment.validated += 1
                writer.write(b"0\r\n\r\n")
        except _RequestLimit:
            return "pi_request_limit"
        except httpx.HTTPStatusError:
            return "pi_http"
        except (httpx.HTTPError, OSError, EOFError):
            return "pi_transport"
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            return "pi_request"
        finally:
            # Give Pi an opaque non-retryable response. If streaming has begun,
            # closing without the final zero chunk marks the stream incomplete.
            if not started:
                writer.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
            writer.close()


def _usage(rows: list[dict]) -> Metrics:
    """Pi separates cache reads/writes from input and includes reasoning in output."""

    def total(key: str, *, positive=False) -> int | None:
        count = 0
        for row in rows:
            value = row.get(key)
            if type(value) is not int or not int(positive) <= value < 2**53:
                return None
            count += value
        return count if rows else None

    # Pi supplies zeroes when a provider omits usage. A completed coding turn
    # requires both input and output, so never report those zeroes as measurements.
    uncached = total("input")
    read, write = total("cacheRead"), total("cacheWrite")
    inputs = None
    if (
        uncached is not None
        and read is not None
        and write is not None
        and all(r["input"] + r["cacheRead"] + r["cacheWrite"] > 0 for r in rows)
    ):
        inputs = uncached + read + write
    return {
        "input_tokens": inputs,
        "uncached_tokens": uncached if inputs else None,
        "cached_tokens": read if inputs else None,
        "cache_write_tokens": write if inputs else None,
        "output_tokens": total("output", positive=True),
        "reasoning_tokens": total("reasoning"),
    }


def _summarize(
    result: sandbox.Result,
    start: int,
    elapsed: float,
    bridge_error: str | None = None,
    sent: list[bytes] | None = None,
    coverage: _Coverage | None = None,
) -> PiResult:
    """Use final assistant messages, never cumulative deltas, turn_end or agent_end copies."""
    metrics: Metrics = {
        "exit_s": elapsed,
        "input_tokens": None,
        "output_tokens": None,
        "tool_calls": 0,
        "first_edit_s": None,
        "files_inspected": 0,
        "tool_errors": 0,
        "tool_s": 0.0,
        "retries": 0,
        "compactions": 0,
    }
    trace = result.stdout + b"\n--- stderr ---\n" + result.stderr
    rows, compactions = [], []
    compact_start = None
    compact_failed = False
    threshold = False
    failed_test = None
    failure_at = None
    tool_spans = []
    test_calls = set()
    timeout_tests = set()
    unknown_tests = set()
    active = {}
    seen = set()
    inspected = set()
    answer_truncated = False
    finish = None
    error: str | None = "pi_unsettled"
    answer = ""
    last = None
    try:
        for record in result.stdout.split(b"\n"):
            if not record:
                continue
            stamp, raw = record.split(b"\t", 1)
            t = (int(stamp) - start) / 1e9
            event = json.loads(raw)
            kind = event["type"]
            if not 0 <= t <= elapsed:
                raise ValueError
            if kind == "session":
                metrics["startup_s"] = t
            elif kind == "message_start" and event["message"]["role"] == "user":
                metrics["prompt_s"] = t
            elif kind == "message_update":
                delta = event["assistantMessageEvent"]
                field = {
                    "text_delta": "first_visible_s",
                    "thinking_delta": "first_reasoning_s",
                    "toolcall_delta": "first_tool_delta_s",
                }.get(delta["type"])
                if field and delta.get("delta"):
                    metrics.setdefault(field, t)
                    metrics["last_output_s"] = t
                if delta["type"] == "toolcall_end":
                    metrics.setdefault("first_tool_call_s", t)
            elif kind == "message_end" and event["message"]["role"] == "assistant":
                last = event["message"]
                reason = last["stopReason"]
                finish = (
                    reason
                    if reason in ("stop", "length", "toolUse", "error", "aborted", "deferred")
                    else None
                )
                answer_truncated = event.get("answerTruncated", False)
                rows.append(last.get("usage") or {})
                answer = "".join(p["text"] for p in last["content"] if p["type"] == "text")
                answer = answer.encode(errors="replace").decode()
            elif kind == "tool_execution_start":
                metrics.setdefault("first_tool_start_s", t)
                metrics["tool_calls"] += 1
                name = event["toolName"]
                path = event["args"].get("path")
                if path:
                    path = posixpath.normpath(posixpath.join("/work", path))
                if name == "bash":
                    command = event["args"].get("command") or ""
                    # Preserve the original preview-based failure metric.
                    if _pi_child.is_test_command(command):
                        test_calls.add(event["toolCallId"])
                    if event.get("testCommandV1") is True or (
                        "testCommandV1" not in event and event["toolCallId"] in test_calls
                    ):
                        timeout_tests.add(event["toolCallId"])
                    elif "testCommandV1" not in event and re.search(r"…[0-9a-f]{64}$", command):
                        unknown_tests.add(event["toolCallId"])
                active[event["toolCallId"]] = (t, name, path, len(rows))
                if name in _TOOLS:
                    key = f"{name}_calls"
                    metrics[key] = (metrics.get(key) or 0) + 1
                    if name in ("read", "bash"):
                        item = (name, path if name == "read" else event["args"].get("command"))
                        if item in seen:
                            key = f"repeated_{name}"
                            metrics[key] = (metrics.get(key) or 0) + 1
                        seen.add(item)
            elif kind == "tool_execution_end":
                metrics["last_tool_end_s"] = t
                began, name, path, turn = active.pop(event["toolCallId"])
                if event["isError"] and event["toolCallId"] in test_calls and failed_test is None:
                    failed_test = len(rows)
                if (
                    not event["isError"]
                    and name in _TOOLS
                    and began < (metrics.get("first_useful_s") or float("inf"))
                ):
                    metrics["first_useful_s"] = began
                    metrics["before_tool_reasoning"] = _usage(rows[:turn])["reasoning_tokens"]
                tool_spans.append((began, t))
                if event["isError"] and event["toolCallId"] in timeout_tests and failure_at is None:
                    failure_at = t
                metrics["tool_s"] += t - began
                if event["isError"]:
                    metrics["tool_errors"] += 1
                elif name == "read" and path:
                    inspected.add(path)
                    metrics["files_inspected"] = len(inspected)
                elif name in ("edit", "write") and metrics["first_edit_s"] is None:
                    metrics["first_edit_s"] = t
            elif kind == "auto_retry_start":
                metrics["retries"] += 1
            elif kind == "compaction_start":
                compact_start = t
                threshold = event.get("threshold") is True
                if threshold:
                    metrics["threshold_starts"] = (metrics.get("threshold_starts") or 0) + 1
            elif kind == "compaction_end":
                if compact_start is not None:
                    if event.get("succeeded") and threshold:
                        key = "threshold_after_answer" if rows else "threshold_before_answer"
                        metrics[key] = (metrics.get(key) or 0) + 1
                    metrics["compaction_s"] = (metrics.get("compaction_s") or 0) + t - compact_start
                    compact_start = None
                if not event.get("succeeded"):
                    compact_failed = True
                    continue
                compact = event["result"]
                compactions.append(compact.get("usage") or {})
                metrics["compactions"] += 1
                metrics["before_compaction_tokens"] = compact.get("tokensBefore")
                metrics["after_compaction_estimate"] = compact.get("estimatedTokensAfter")
            elif kind == "agent_settled":
                metrics["settled_s"] = t
                if event["aborted"]:
                    error = "pi_aborted"
                elif last and last["stopReason"] == "length":
                    error = "pi_length"
                elif last and last["stopReason"] == "stop" and not active and answer.strip():
                    error = None
                else:
                    error = "pi_model"
        metrics.update(_usage(rows + compactions))
        if last and finish in ("stop", "length"):
            metrics["empty_answer"] = int(not answer.strip())
        if failed_test is not None:
            metrics["after_failure_reasoning"] = _usage(rows[failed_test:])["reasoning_tokens"]
        if compactions:
            metrics.update({"compaction_" + key: v for key, v in _usage(compactions).items()})
        # Completed durations alone omit the most expensive command on some deadlines.
        # This is the age of an open event at exit, never billed as additional tool time.
        if result.timed_out and not result.truncated:
            metrics["timeout_open_tools_v1"] = len(active)
            metrics["timeout_open_tests_v1"] = (
                None if active.keys() & unknown_tests else len(active.keys() & timeout_tests)
            )
            if active:
                metrics["timeout_oldest_open_s_v1"] = elapsed - min(v[0] for v in active.values())
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        error = "pi_protocol"

    metrics["elapsed_s"] = metrics.get("settled_s", elapsed)
    if bridge_error == "session_leak":
        error = bridge_error
    elif result.timed_out:
        error = "pi_timeout"
    elif result.truncated or answer_truncated:
        error = "pi_truncated"
    elif bridge_error:
        error = bridge_error
    elif compact_failed or compact_start is not None:
        error = "pi_compaction"
    elif result.returncode:
        if "startup_s" not in metrics:
            error = "pi_setup"
        elif not rows or not error:
            error = "pi_process"
    metrics["assistant_messages"] = len(rows)
    if sent is not None:
        metrics["bridge_requests"] = len(sent)
        if len(sent) != len(rows) + len(compactions) or (
            coverage is not None and coverage.validated != len(sent)
        ):
            error = error or "pi_request_mismatch"
            metrics.update(_usage([]))
        elif coverage:
            if (
                len(coverage.payloads) == len(sent)
                and metrics.get("settled_s") is not None
                and not active
                and not error
            ):
                metrics.update(phases.aggregate(coverage.payloads))
                metrics["phase_tools_s"] = phases.union(tool_spans)
                if failure_at is not None and not unknown_tests:
                    metrics["phase_recovery_s"] = float(metrics["settled_s"] or 0) - failure_at
            # Pi may synthesize zeroes when the upstream omitted usage.
            if coverage.missing & {"cached_tokens", "input_tokens"}:
                metrics["uncached_tokens"] = None
            for key in coverage.missing:
                metrics[key] = None
    if coverage:
        for ordinal, budget in coverage.requested.items():
            metrics[f"requested_thinking_{ordinal}"] = budget
        for key, peak in coverage.peaks.items():
            metrics[f"max_reply_{key}"] = peak
            if key in coverage.missing or sent is None or coverage.validated != len(sent):
                metrics[f"max_reply_{key}_incomplete"] = 1
        metrics.update(coverage.treatment.metrics(answer, finish))
        if coverage.route:
            metrics.update(openrouter.accounting(coverage.receipts))
    # Hash ordered, fixed-width request body digests. No headers or credentials.
    request_hash = hashlib.sha256(b"".join(sent)).hexdigest() if sent else None
    return PiResult(
        error, metrics, answer, trace, request_hash, finish, sent[0].hex() if sent else None
    )


async def run_pi(
    workspace: Path,
    prompt: str,
    *,
    url: str,
    model: str,
    context: int,
    reasoning: str,
    timeout: float,
    api_key: str | None = None,
    route: openrouter.Route | None = None,
    sampling: dict | None = None,
    persist: bool = False,
    compact_at: int | None = None,
    forbidden: str | None = None,
    review: bool = False,
    python_tests: bool = False,
    output_limit: int = 16384,
    thinking_budget: int | None = None,
    unified: bool = False,
    engine: str = "generic",
    diagnostic_dir: Path | None = None,
    panel_fixture: bool = False,
) -> PiResult:
    from . import test_quality

    if (
        reasoning not in ("off", "low", "medium", "high", "xhigh")
        or set(sampling or {}) - _SAMPLING
    ):
        raise ValueError("invalid Pi profile")
    from . import quality_budget

    if unified:
        quality_budget.check_context(context)
        if timeout != quality_budget.TIMEOUT:
            raise ValueError("Invalid quality deadline.")
        if route or thinking_budget is not None:
            raise ValueError("Invalid quality budget override.")
        output_limit = quality_budget.OUTPUT
    cap = min(output_limit, context // 4)
    if not 0 < output_limit <= 32768 or (
        thinking_budget is not None
        and (route or reasoning == "off" or not 0 < thinking_budget < cap)
    ):
        raise ValueError("invalid Pi budget")
    fixed = {
        "model": model,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": cap,
        "chat_template_kwargs": {"enable_thinking": reasoning != "off"},
        **(sampling or {}),
    }
    if thinking_budget is not None:
        fixed["thinking_budget_tokens"] = thinking_budget
    if unified and reasoning != "off":
        fixed["thinking_budget_tokens"] = quality_budget.THINKING
    if reasoning != "off":
        fixed["reasoning_effort"] = reasoning
    session = (
        ["--session-dir", "/work/.sessions", "--session-id", "controlled"]
        if persist
        else ["--no-session"]
    )
    # fmt: off
    command = [
        "python3", "-I", "/child.py", "/usr/bin/pi", "--print", "--mode", "json",
        "--offline", *session, "--no-extensions", "--no-skills",
        "--no-prompt-templates", "--no-context-files", "--no-mcp", "--no-themes",
        "--no-approve", "--agent-dir", "/tmp/agent", "--provider", "maxbrrr",
        "--model", "controlled", "--tools", ",".join(_TOOLS), "--thinking", reasoning,
    ]
    # fmt: on
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    sent: list[bytes] = []
    samples: dict[str, bytes] = {}
    if diagnostic_dir is not None and (route or api_key):
        raise ValueError("Diagnostic capture requires a credential-free local target.")

    async def record(request: httpx.Request):
        if len(sent) >= (quality_budget.REQUESTS if unified else _MAX_REQUESTS):
            raise _RequestLimit
        sent.append(hashlib.sha256(request.content).digest())
        if diagnostic_dir is not None:
            # Keep two bounded snapshots, never headers, outside the sandbox.
            if len(sent) == 1 and len(request.content) <= 512 * 1024:
                samples["first"] = request.content
            samples.pop("last", None)
            if len(request.content) <= 512 * 1024:
                samples["last"] = request.content

    async with httpx.AsyncClient(
        trust_env=False, headers=headers, timeout=timeout, event_hooks={"request": [record]}
    ) as http:
        with TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as listener:
            control = Path(tmp)
            (control / "provider").write_text(json.dumps(_provider(context, cap)))
            (control / "prompt").write_text(prompt)
            if panel_fixture:
                (control / "panel-fixture-v1").touch()
            if compact_at is not None:
                if not 1024 <= compact_at <= context - cap:
                    raise ValueError("invalid compaction threshold")
                (control / "reserve").write_text(str(context - compact_at))
            listener.bind(str(control / "socket"))
            listener.listen(2)
            listener.setblocking(False)
            coverage = _Coverage(
                engine=engine, route=route, treatment=harness.Treatment(review=review)
            )
            bridge = asyncio.create_task(_bridge(listener, http, url, fixed, coverage, forbidden))
            try:
                start = time.monotonic_ns()
                result = await sandbox.run(
                    workspace,
                    command,
                    timeout=timeout,
                    extra_ro={
                        **(test_quality.dependencies() if python_tests else {}),
                        "/control": control,
                        "/child.py": Path(__file__).with_name("_pi_child.py"),
                    },
                    env=test_quality.PY_ENV if python_tests else None,
                )
                elapsed = (time.monotonic_ns() - start) / 1e9
            finally:
                bridge.cancel()
                bridge_error = None
                with suppress(asyncio.CancelledError):
                    bridge_error = await bridge
    if diagnostic_dir is not None:
        from . import history

        for label, raw in samples.items():
            history.atomic(diagnostic_dir / f"{label}.wire.json", raw.decode(), create=True)
        history.atomic(
            diagnostic_dir / "turns.json", json.dumps([h.hex() for h in sent]), create=True
        )
    return _summarize(result, start, elapsed, bridge_error, sent, coverage)
