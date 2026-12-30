"""Use the installed Pi and its real tools against a loopback simulator only."""

import asyncio
import hashlib
import io
import json
import time

import pytest

from maxbrrr import _pi_child, pi, sandbox


@pytest.mark.parametrize(
    ("reasoning", "limited"),
    [("off", False), ("high", False), ("medium", True), ("low", False), ("xhigh", False)],
)
async def test_real_pi_tool_and_followup(tmp_path, monkeypatch, reasoning, limited):
    if limited:
        monkeypatch.setattr(pi, "_MAX_REQUESTS", 1)
    monkeypatch.setenv("MAXBRRR_API_KEY", "synthetic-credential")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "/private/unrelated")
    (tmp_path / "AGENTS.md").write_text("unrelated-project-instructions")
    requests = []
    headers = []
    hashes = []
    command = """
        test -z "$MAXBRRR_API_KEY" && test ! -e /grader && test ! -e /home &&
        test "$PWD" = /work && echo works > edited && echo private-tool-output
    """

    if reasoning == "low":
        command = (
            "test ! -e /deps/maxbrrr && test ! -e /deps/maxbrrr.pth && "
            "python3 -c 'import pytest, pydantic, httpx' && " + command
        )
    else:
        command = "test ! -e /deps && " + command

    if reasoning == "xhigh":
        command = (
            'test "$(stat -c %Y /work)" = 946684800 && '
            'test "$(stat -c %Y AGENTS.md)" = 946684800 && ' + command
        )

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        headers.append(head)
        n = int(head.lower().split(b"content-length: ")[1].split(b"\r")[0])
        raw = await reader.readexactly(n)
        hashes.append(hashlib.sha256(raw).digest())
        body = json.loads(raw)
        requests.append(body)
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
        )
        if len(requests) == 1:
            delta = {
                "tool_calls": [
                    {
                        "id": "call1",
                        "index": 0,
                        "type": "function",
                        "function": {
                            "name": "bash",
                            "arguments": json.dumps({"command": command}),
                        },
                    }
                ]
            }
            reason = "tool_calls"
        else:
            delta = {"content": "done\u2028now"}
            reason = "stop"
        for chunk in [
            {
                "choices": [
                    {"index": 0, "delta": {"role": "assistant", "reasoning_content": "think"}}
                ]
            },
            {"choices": [{"index": 0, "delta": delta}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
            {
                "choices": [],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 9,
                    "total_tokens": 21,
                    "prompt_tokens_details": {"cached_tokens": 2},
                    "completion_tokens_details": {"reasoning_tokens": 3},
                },
            },
        ]:
            writer.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        writer.write(b"data: [DONE]\n\n")
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
        result = await pi.run_pi(
            tmp_path,
            "hello",
            url=url,
            model="private/model",
            context=131072,
            reasoning=reasoning,
            python_tests=reasoning == "low",
            panel_fixture=reasoning == "xhigh",
            timeout=15,
            api_key="synthetic-credential",
            sampling={"temperature": 0.3, "seed": 123},
            persist=reasoning == "high",
        )
        if limited:
            assert result.error == "pi_request_limit"
            assert result.metrics["bridge_requests"] == len(requests) == 1
            return
        assert result.error is None
        assert result.finish == "stop"
        assert result.metrics["phase_requests"] == 2
        assert result.metrics["phase_wait_s"] >= 0
        assert result.metrics["bridge_requests"] == result.metrics["assistant_messages"] == 2
        assert result.request_hash == hashlib.sha256(b"".join(hashes)).hexdigest()
        if reasoning == "high":
            resumed = await pi.run_pi(
                tmp_path,
                "follow up",
                url=url,
                model="private/model",
                context=131072,
                reasoning=reasoning,
                timeout=15,
                api_key="synthetic-credential",
                sampling={"temperature": 0.3, "seed": 123},
                persist=True,
            )
            assert resumed.error is None, resumed.trace[-800:]
            assert resumed.metrics["assistant_messages"] == resumed.metrics["bridge_requests"] == 1
            assert len(requests) == 3
            history = requests[2]["messages"]
            assert any(
                m["role"] == "tool" and "private-tool-output" in m["content"] for m in history
            )
            assert "follow up" in json.dumps(history[-1])
        else:
            assert not (tmp_path / ".sessions").exists()
            assert len(requests) == 2

    assert result.error is None
    assert (tmp_path / "edited").read_text() == "works\n"
    assert result.text == "done\u2028now"
    assert "private-tool-output" in requests[1]["messages"][-1]["content"]
    for head, body in zip(headers, requests, strict=True):
        assert head.startswith(b"POST /v1/chat/completions HTTP/1.1")
        assert b"authorization: bearer synthetic-credential" in head.lower()
        assert "unrelated-project-instructions" not in json.dumps(body)
        assert sorted(t["function"]["name"] for t in body["tools"]) == [
            "bash",
            "edit",
            "read",
            "write",
        ]
        assert body["model"] == "private/model"
        assert body["max_tokens"] == 16384
        assert body["stream_options"] == {"include_usage": True}
        assert body["temperature"] == 0.3 and body["seed"] == 123
        assert body["chat_template_kwargs"]["enable_thinking"] is (reasoning != "off")
        assert body.get("reasoning_effort") == (None if reasoning == "off" else reasoning)
    assert b"private-tool-output" in result.trace
    assert b"synthetic-credential" not in result.trace
    assert b"private/model" not in result.trace
    m = result.metrics
    assert all(v is None or type(v) in (float, int) for v in m.values())
    assert m["input_tokens"] == 24 and m["output_tokens"] == 18
    assert m["reasoning_tokens"] == 6 and m["cached_tokens"] == 4 and m["uncached_tokens"] == 20
    assert 0 < m["startup_s"] <= m["prompt_s"] <= m["first_reasoning_s"] <= m["first_tool_call_s"]
    assert m["first_tool_call_s"] <= m["first_tool_start_s"] < m["last_tool_end_s"]
    assert m["last_tool_end_s"] <= m["first_visible_s"] <= m["last_output_s"] <= m["settled_s"]
    assert m["tool_calls"] == m["bash_calls"] == 1 and m["tool_errors"] == 0 and m["tool_s"] > 0
    assert m["elapsed_s"] == m["settled_s"] <= m["exit_s"]


async def test_redirect_is_never_followed(tmp_path):
    paths = []

    async def redirect(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        paths.append(head.split(b" ")[1])
        writer.write(
            b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /wrong\r\n"
            b"Connection: close\r\n\r\nprivate-server-error"
        )
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(redirect, "127.0.0.1", 0) as server:
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
        result = await pi.run_pi(
            tmp_path, "hello", url=url, model="mock", context=131072, reasoning="medium", timeout=15
        )
    assert paths == [b"/v1/chat/completions"]
    assert result.error == "pi_http"
    assert b"private-server-error" not in result.trace


def test_untrusted_input_is_rebuilt():
    body = {
        "stream": True,
        "model": "controlled",
        "messages": [{"role": "user", "content": "hi"}],
        "max_tokens": 10**9,
        "chat_template": "private",
        "headers": {"X": "Y"},
    }
    fixed = {"model": "fixture", "max_tokens": 512}
    assert pi._request(json.dumps(body).encode(), fixed) == fixed | {"messages": body["messages"]}
    body["messages"][0]["content"] = [{"type": "image_url", "image_url": {"url": "file:///x"}}]
    with pytest.raises(ValueError):
        pi._request(json.dumps(body).encode(), fixed)


def test_requires_settlement_and_successful_exit():
    out = (
        b'1\t{"type":"session"}\n'
        b'10\t{"type":"message_end","message":{"role":"assistant","stopReason":"stop",'
        b'"content":[{"type":"text","text":"ok"}],"usage":{"input":0,"output":0}}}\n'
        b'11\t{"type":"agent_end","willRetry":true}\n'
    )

    def run(*, code=0, **kwargs):
        return pi._summarize(sandbox.Result(code, out, b"private-path", **kwargs), 0, 1)

    assert run().error == "pi_unsettled"
    assert run().metrics["input_tokens"] is run().metrics["output_tokens"] is None
    out += b'12\t{"type":"agent_settled","aborted":false}\n'
    assert run(code=1).error == "pi_process"
    assert run(truncated=True).error == "pi_truncated"
    assert run(timed_out=True).error == "pi_timeout"
    out += b"broken\n"
    assert run().error == "pi_protocol"


def test_long_session_reduces_snapshots_before_output_limit():
    usage = {"input": 9, "cacheRead": 2, "cacheWrite": 0, "output": 7, "reasoning": 1}
    blob = "X" * 64000
    events = [
        {"type": "session"},
        {"type": "message_start", "message": {"role": "user", "content": blob}},
        *[
            {
                "type": "message_update",
                "usage": {"output": 1},
                "assistantMessageEvent": {"type": "thinking_delta", "delta": blob},
            }
        ]
        * 40,
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [{"type": "thinking", "thinking": blob}],
                "stopReason": "toolUse",
                "usage": usage,
            },
        },
        *[{"type": "tool_execution_update", "partialResult": {"text": blob}}] * 80,
    ]
    for index, (name, path, failed) in enumerate(
        [
            ("read", "a.py", False),
            ("read", "./a.py", False),
            ("read", "missing.py", True),
            ("edit", "a.py", True),
            ("write", "b.py", False),
        ]
    ):
        events.extend(
            [
                {
                    "type": "tool_execution_start",
                    "toolCallId": str(index),
                    "toolName": name,
                    "args": {"path": path, "content": blob},
                },
                {
                    "type": "tool_execution_end",
                    "toolCallId": str(index),
                    "isError": failed,
                    "result": {"content": [{"type": "text", "text": blob}]},
                },
            ]
        )
    events.extend(
        [
            *[{"type": "turn_end", "message": blob}] * 30,
            {
                "type": "message_update",
                "assistantMessageEvent": {"type": "text_delta", "delta": "f"},
            },
            {
                "type": "message_update",
                "assistantMessageEvent": {"type": "text_delta", "delta": "inal"},
            },
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "final"}],
                    "stopReason": "stop",
                    "usage": usage,
                },
            },
            {"type": "agent_end", "messages": [blob]},
            {"type": "agent_settled", "aborted": False},
        ]
    )
    raw = [json.dumps(e).encode() + b"\n" for e in events]
    assert sum(map(len, raw)) > 2 * sandbox._OUTPUT_LIMIT
    out = io.BytesIO()
    start = time.monotonic_ns()
    _pi_child._stream(raw, out)
    assert len(out.getvalue()) < 8192
    assert b"X" * 513 not in out.getvalue()
    result = sandbox.Result(0, out.getvalue(), b"")
    summary = pi._summarize(result, start, 10, sent=[b"a", b"b"])
    assert summary.error is None and summary.text == "final" and summary.finish == "stop"
    metrics = summary.metrics
    assert metrics["input_tokens"] == 22 and metrics["output_tokens"] == 14
    assert metrics["first_reasoning_s"] < metrics["first_visible_s"] < metrics["last_output_s"]
    assert metrics["files_inspected"] == 1 and metrics["repeated_read"] == 1
    assert metrics["tool_errors"] == 2 and metrics["tool_calls"] == 5
    assert metrics["first_edit_s"] == metrics["last_tool_end_s"] < metrics["elapsed_s"]
    assert pi._summarize(result, start, 10, sent=[b"a"]).error == "pi_request_mismatch"
    interrupted = sandbox.Result(1, out.getvalue(), b"", timed_out=True)
    for count in (2, 3):
        partial = pi._summarize(
            interrupted, start, 10, sent=[b"a"] * count, coverage=pi._Coverage(validated=1)
        )
        assert partial.error == "pi_timeout"
        assert partial.metrics["input_tokens"] is partial.metrics["output_tokens"] is None


def test_qwen_reasoning_followup():
    fixed = {"model": "qwen4", "reasoning_effort": "high"}
    assistant = {
        "role": "assistant",
        "content": "",
        "reasoning": "private reasoning",
        "tool_calls": [
            {"id": "call", "type": "function", "function": {"name": "read", "arguments": "{}"}}
        ],
    }

    def submit(message):
        return pi._request(
            json.dumps(
                {
                    "model": "controlled",
                    "stream": True,
                    "reasoning_effort": "high",
                    "messages": [
                        message,
                        {"role": "tool", "content": "ok", "tool_call_id": "call"},
                    ],
                }
            ).encode(),
            fixed,
        )

    assert submit(assistant)["messages"][0] == assistant
    for extra in (
        {"reasoning": {}},
        {"role": "user"},
        {"reasoning_content": "other"},
        {"other": True},
    ):
        with pytest.raises(ValueError):
            submit(assistant | extra)


def test_summary_cap_is_bounded():
    fixed = {"model": "demo", "max_tokens": 1024}
    for cap, expected in [(123, 123), (0, 1024), (9000, 1024)]:
        raw = json.dumps(
            {
                "model": "controlled",
                "stream": True,
                "messages": [{"role": "user", "content": "summary"}],
                "max_tokens": cap,
            }
        ).encode()
        assert pi._request(raw, fixed)["max_tokens"] == expected


@pytest.mark.parametrize(
    ("model", "finish", "done", "count", "expected"),
    [
        ("m", "stop", True, None, None),
        ("other", "stop", True, 1, "pi_model_mismatch"),
        ("m", None, True, 1, "pi_missing_finish"),
        ("m", "stop", False, 1, "pi_disconnect"),
        ("m", "stop", True, 5, "pi_over_cap"),
        ("m", "stop", True, -1, "pi_invalid_usage"),
    ],
)
async def test_bridge_validation(model, finish, done, count, expected):
    import httpx

    event = {
        "model": model,
        "choices": [{"delta": {"content": "yes"}, "finish_reason": finish}],
        "usage": {"completion_tokens": count},
    }
    payload = "data: " + json.dumps(event) + "\n\n" + ("data: [DONE]\n\n" if done else "")
    blocks = httpx.Response(200, content=payload).aiter_bytes(chunk_size=3)
    assert await pi._validate_response(blocks, {"model": "m", "max_tokens": 4}, None) == expected


async def test_partial_usage_and_interrupted_leak():
    import httpx

    def chunks(events):
        return httpx.Response(
            200,
            content="".join(
                "data: " + (json.dumps(e) if isinstance(e, dict) else e) + "\n\n" for e in events
            ),
        ).aiter_bytes()

    req = {"model": "m", "max_tokens": 5}
    missing = set()
    event = {
        "choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}],
        "usage": {"completion_tokens": 2},
    }
    assert await pi._validate_response(chunks([event, "[DONE]"]), req, None, missing) is None
    assert missing == {"input_tokens", "cached_tokens", "reasoning_tokens"}
    for key in ("reasoning_content", "arguments"):
        events = []
        for part in ("se", "cret"):
            delta = (
                {key: part} if key != "arguments" else {"tool_calls": [{"function": {key: part}}]}
            )
            events.append({"choices": [{"delta": delta}]})
        assert await pi._validate_response(chunks(events), req, "secret") == "session_leak"

    first = {"type": "reasoning.text", "format": "unknown", "index": 0, "text": "se"}
    last = first | {"index": 1, "text": "cret"}
    for deltas in (
        [{"reasoning_details": [first, last]}],
        [{"reasoning_details": [first]}, {"reasoning_details": [last]}],
        [{"reasoning": "se"}, {"reasoning_details": [last]}],
    ):
        events = [{"choices": [{"delta": delta}]} for delta in deltas]
        assert await pi._validate_response(chunks(events), req, "secret") == "session_leak"

    duplicate = {"reasoning": "se", "reasoning_details": [first]}
    events = [{"choices": [{"delta": duplicate, "finish_reason": "stop"}]}, "[DONE]"]
    assert await pi._validate_response(chunks(events), req, "sese") is None
    duplicate["reasoning_details"] = [{"type": "reasoning.encrypted", "data": "opaque"}]
    assert await pi._validate_response(chunks(events), req, None) == "pi_malformed"


def test_timeout_separates_unfinished_tests_from_completed_tool_time():
    out = (
        b'1000000000\t{"type":"tool_execution_start","toolCallId":"a","toolName":"bash","args":{"command":"go test ./..."}}\n'
        b'2000000000\t{"type":"tool_execution_start","toolCallId":"b","toolName":"read","args":{"path":"a"}}\n'
        b'3000000000\t{"type":"tool_execution_end","toolCallId":"b","isError":false}\n'
    )
    result = pi._summarize(sandbox.Result(1, out, b"", timed_out=True), 0, 10)
    assert result.error == "pi_timeout"
    assert result.metrics["tool_s"] == 1
    assert result.metrics["timeout_open_tools_v1"] == 1
    assert result.metrics["timeout_open_tests_v1"] == 1
    assert result.metrics["timeout_oldest_open_s_v1"] == 9
    for data, truncated in [(out, True), (out + b"bad", False)]:
        result = pi._summarize(
            sandbox.Result(1, data, b"", timed_out=True, truncated=truncated), 0, 10
        )
        assert "timeout_open_tools_v1" not in result.metrics
    done = out + b'4000000000\t{"type":"tool_execution_end","toolCallId":"a","isError":true}\n'
    result = pi._summarize(sandbox.Result(1, done, b"", timed_out=True), 0, 10)
    assert result.metrics["timeout_open_tools_v1"] == 0
    assert "timeout_oldest_open_s_v1" not in result.metrics


def test_long_bash_commands_keep_a_test_flag_without_retaining_the_suffix():
    event = _pi_child._project(
        {
            "type": "tool_execution_start",
            "toolCallId": "a",
            "toolName": "bash",
            "args": {"command": "echo " + "x" * 700 + " && go test ./private"},
        }
    )
    assert event["testCommandV1"] is True
    assert len(event["args"]["command"]) == 512 and "private" not in str(event)
    for expected in [1, None]:
        data = b"1\t" + json.dumps(event).encode() + b"\n"
        result = pi._summarize(sandbox.Result(1, data, b"", timed_out=True), 0, 3)
        assert result.metrics["timeout_open_tests_v1"] == expected
        event.pop("testCommandV1", None)


def test_hosted_text_reasoning_echo_only():
    part = {"type": "reasoning.text", "format": "unknown", "index": 0, "text": "prior step"}
    assistant = {"role": "assistant", "content": "answer", "reasoning_details": [part]}

    def raw(message):
        return json.dumps({"model": "controlled", "stream": True, "messages": [message]}).encode()

    assert pi._request(raw(assistant), {}, hosted=True) == {"messages": [assistant]}
    with pytest.raises(ValueError):
        pi._request(raw(assistant), {})
    for changes in ({"role": "user"}, {"reasoning": "duplicate"}, {"reasoning_details": None}):
        with pytest.raises(ValueError):
            pi._request(raw(assistant | changes), {}, hosted=True)
    for invalid in (
        {"type": "reasoning.encrypted"},
        {"url": "file:///x"},
        {"text": {}},
        {"format": []},
        {"index": True},
        {"index": -1},
    ):
        with pytest.raises(ValueError):
            pi._request(raw(assistant | {"reasoning_details": [part | invalid]}), {}, hosted=True)


def test_relay_disconnect_does_not_log_through_buffered_stderr(monkeypatch, capfd):
    # Exercise the actual socketserver exception path without a live provider.
    import socket

    class Disconnected(_pi_child.Relay):
        def do_POST(self):
            raise BrokenPipeError("private response bytes")

    def unexpected_stderr(*args, **kwargs):
        pytest.fail("relay used buffered stderr on the daemon thread")

    with _pi_child.RelayServer(("127.0.0.1", 0), Disconnected) as server:
        server.timeout = 2
        with socket.create_connection(server.server_address, timeout=2) as client:
            client.sendall(b"POST /v1/chat/completions HTTP/1.0\r\nContent-Length: 0\r\n\r\n")
            with monkeypatch.context() as m:
                m.setattr(_pi_child.sys.stderr, "write", unexpected_stderr)
                server.handle_request()
            assert client.recv(1) == b""
    assert capfd.readouterr().err == "Pi relay exception: BrokenPipeError\n"


def test_relay_shutdown_with_closed_stderr():
    import subprocess
    import sys

    child = r"""
import os,socket,threading,sys
import importlib.util
spec=importlib.util.spec_from_file_location("child",sys.argv[1])
child=importlib.util.module_from_spec(spec)
spec.loader.exec_module(child)
finished=threading.Event()
class Disconnect(child.Relay):
    def do_POST(self):
        raise BrokenPipeError("private message")
class Server(child.RelayServer):
    def handle_error(self,request,address):
        super().handle_error(request,address)
        finished.set()
with Server(("127.0.0.1",0),Disconnect) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with socket.create_connection(server.server_address,timeout=2) as c:
        c.sendall(b"NOT A VALID REQUEST LINE\r\n\r\n")
        assert c.recv(1024)
    os.close(2)
    with socket.create_connection(server.server_address,timeout=2) as c:
        c.sendall(b"POST / HTTP/1.0\r\n\r\n")
        assert finished.wait(2)
"""
    result = subprocess.run(
        [sys.executable, "-IB", "-c", child, _pi_child.__file__],
        check=False,
        capture_output=True,
        timeout=8,
    )
    assert result.returncode == 0 and not result.stderr
