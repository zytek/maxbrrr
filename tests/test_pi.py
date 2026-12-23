"""Use the installed Pi and its real tools against a loopback simulator only."""

import asyncio
import json

import pytest

from spark_eval import pi, sandbox


@pytest.mark.parametrize("reasoning", ["off", "high"])
async def test_real_pi_tool_and_followup(tmp_path, monkeypatch, reasoning):
    monkeypatch.setenv("SPARK_EVAL_API_KEY", "synthetic-credential")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", "/private/unrelated")
    (tmp_path / "AGENTS.md").write_text("unrelated-project-instructions")
    requests = []
    headers = []
    command = """
        test -z "$SPARK_EVAL_API_KEY" && test ! -e /grader && test ! -e /home &&
        test "$PWD" = /work && echo works > edited && echo private-tool-output
    """

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        headers.append(head)
        n = int(head.lower().split(b"content-length: ")[1].split(b"\r")[0])
        body = json.loads(await reader.readexactly(n))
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
            timeout=15,
            api_key="synthetic-credential",
            sampling={"temperature": 0.3, "seed": 123},
        )

    assert result.error is None
    assert (tmp_path / "edited").read_text() == "works\n"
    assert result.text == "done\u2028now"
    assert len(requests) == 2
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
