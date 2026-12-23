"""Fresh Pi sessions. Only error and metrics are publishable."""

import asyncio
import json
import socket
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from . import sandbox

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
                "compat": {
                    "maxTokensField": "max_tokens",
                    "supportsStore": False,
                    "supportsReasoningEffort": True,
                },
            }
        ],
    }


def _request(raw: bytes, fixed: dict) -> dict:
    """The socket is visible to tools. Rebuild text-only requests on the trusted side."""
    body = json.loads(raw)
    if body["model"] != "controlled" or body["stream"] is not True:
        raise ValueError
    if body.get("reasoning_effort") != fixed.get("reasoning_effort"):
        raise ValueError
    request = fixed.copy()
    messages = body["messages"]
    if not isinstance(messages, list) or not messages:
        raise ValueError
    for msg in messages:
        if msg["role"] not in ("system", "user", "assistant", "tool"):
            raise ValueError
        content = msg.get("content")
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
        if sorted(t["function"]["name"] for t in tools) != sorted(_TOOLS):
            raise ValueError
        request["tools"] = tools
    return request


async def _bridge(listener: socket.socket, http: httpx.AsyncClient, url: str, fixed: dict):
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
            data = _request(await reader.readexactly(n), fixed)
            async with http.stream("POST", url + "/chat/completions", json=data) as response:
                response.raise_for_status()
                started = True
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                    b"Connection: close\r\nTransfer-Encoding: chunked\r\n\r\n"
                )
                async for block in response.aiter_bytes():
                    writer.write(b"%x\r\n" % len(block) + block + b"\r\n")
                    await writer.drain()
                writer.write(b"0\r\n\r\n")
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
    result: sandbox.Result, start: int, elapsed: float, bridge_error: str | None = None
) -> PiResult:
    """Use final assistant messages, never cumulative deltas, turn_end or agent_end copies."""
    metrics: Metrics = {
        "exit_s": elapsed,
        "input_tokens": None,
        "output_tokens": None,
        "tool_calls": 0,
        "tool_errors": 0,
        "tool_s": 0.0,
        "retries": 0,
        "compactions": 0,
    }
    trace = result.stdout + b"\n--- stderr ---\n" + result.stderr
    rows, compactions = [], []
    active = {}
    seen = set()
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
                rows.append(last.get("usage") or {})
                answer = "".join(p["text"] for p in last["content"] if p["type"] == "text")
                answer = answer.encode(errors="replace").decode()
            elif kind == "tool_execution_start":
                metrics.setdefault("first_tool_start_s", t)
                active[event["toolCallId"]] = t
                metrics["tool_calls"] += 1
                name = event["toolName"]
                if name in _TOOLS:
                    key = f"{name}_calls"
                    metrics[key] = (metrics.get(key) or 0) + 1
                    if name in ("read", "bash"):
                        item = (name, event["args"].get("path" if name == "read" else "command"))
                        if item in seen:
                            key = f"repeated_{name}"
                            metrics[key] = (metrics.get(key) or 0) + 1
                        seen.add(item)
            elif kind == "tool_execution_end":
                metrics["last_tool_end_s"] = t
                metrics["tool_s"] += t - active.pop(event["toolCallId"])
                metrics["tool_errors"] += int(bool(event["isError"]))
            elif kind == "auto_retry_start":
                metrics["retries"] += 1
            elif kind == "compaction_end":
                compactions.append((event.get("result") or {}).get("usage") or {})
                metrics["compactions"] += 1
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
        if compactions:
            metrics.update({"compaction_" + key: v for key, v in _usage(compactions).items()})
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        error = "pi_protocol"

    metrics["elapsed_s"] = metrics.get("settled_s", elapsed)
    if result.timed_out:
        error = "pi_timeout"
    elif result.truncated:
        error = "pi_truncated"
    elif bridge_error:
        error = bridge_error
    elif result.returncode:
        if "startup_s" not in metrics:
            error = "pi_setup"
        elif not rows or not error:
            error = "pi_process"
    return PiResult(error, metrics, answer, trace)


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
    sampling: dict | None = None,
) -> PiResult:
    if reasoning not in ("off", "medium", "high") or set(sampling or {}) - _SAMPLING:
        raise ValueError("invalid Pi profile")
    cap = min(16384, context // 4)
    fixed = {
        "model": model,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": cap,
        "chat_template_kwargs": {"enable_thinking": reasoning != "off"},
        **(sampling or {}),
    }
    if reasoning != "off":
        fixed["reasoning_effort"] = reasoning
    # fmt: off
    command = [
        "python3", "-I", "/child.py", "/usr/bin/pi", "--print", "--mode", "json",
        "--offline", "--no-session", "--no-extensions", "--no-skills",
        "--no-prompt-templates", "--no-context-files", "--no-mcp", "--no-themes",
        "--no-approve", "--agent-dir", "/tmp/agent", "--provider", "spark",
        "--model", "controlled", "--tools", ",".join(_TOOLS), "--thinking", reasoning,
    ]
    # fmt: on
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(trust_env=False, headers=headers, timeout=timeout) as http:
        with TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as listener:
            control = Path(tmp)
            (control / "provider").write_text(json.dumps(_provider(context, cap)))
            (control / "prompt").write_text(prompt)
            listener.bind(str(control / "socket"))
            listener.listen(2)
            listener.setblocking(False)
            bridge = asyncio.create_task(_bridge(listener, http, url, fixed))
            try:
                start = time.monotonic_ns()
                result = await sandbox.run(
                    workspace,
                    command,
                    timeout=timeout,
                    extra_ro={
                        "/control": control,
                        "/child.py": Path(__file__).with_name("_pi_child.py"),
                    },
                )
                elapsed = (time.monotonic_ns() - start) / 1e9
            finally:
                bridge.cancel()
                bridge_error = None
                with suppress(asyncio.CancelledError):
                    bridge_error = await bridge
    return _summarize(result, start, elapsed, bridge_error)
