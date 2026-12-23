import asyncio
import json
import re

from spark_eval import sessions
from spark_eval.config import Profile
from spark_eval.domain import Run


async def test_two_pi_sessions_resume(tmp_path):
    seen = []

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        size = int(head.lower().split(b"content-length: ")[1].split(b"\r")[0])
        body = json.loads(await reader.readexactly(size))
        messages = body["messages"]
        tool = [m for m in messages if m["role"] == "tool"]
        if not tool:
            delta = {
                "tool_calls": [
                    {
                        "id": "call1",
                        "index": 0,
                        "type": "function",
                        "function": {
                            "name": "read",
                            "arguments": json.dumps({"path": "release.txt"}),
                        },
                    }
                ]
            }
            reason = "tool_calls"
        else:
            code = re.search(r"[a-f0-9]{16}", json.dumps(tool[0]["content"]))
            assert code
            seen.append(code[0])
            delta = {"content": "128" if "# module" in json.dumps(messages[-1]) else code[0]}
            reason = "stop"
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
        )
        for chunk in [
            {"choices": [{"index": 0, "delta": {"role": "assistant"}}]},
            {"choices": [{"index": 0, "delta": delta}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
            {
                "choices": [],
                "usage": {"prompt_tokens": 2500, "completion_tokens": 12, "total_tokens": 2512},
            },
        ]:
            writer.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        writer.write(b"data: [DONE]\n\n")
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        p = Profile(
            url=f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1",
            model="model",
            context=131072,
        )
        r = Run(
            profile="test",
            engine="generic",
            model="model",
            protocol="sessions-v1",
            evaluator="test",
            settings={},
            attempts=sessions.plan(),
        )
        await sessions.run(tmp_path, r, p, 20, lambda: None)
    assert len(set(seen)) == 2 and seen == [seen[0], seen[1], seen[1], seen[0], seen[1]], seen
    assert [
        (a.key, a.status, a.error, a.metrics.get("tool_calls"))
        for a in r.attempts
        if a.status != "pass"
    ] == []
    assert all(value not in r.model_dump_json() for value in seen)


async def test_hidden_reasoning_leak():
    import httpx

    from spark_eval.pi import _validate_response

    def event(value):
        return (
            "data: " + json.dumps({"choices": [{"delta": {"reasoning_content": value}}]}) + "\n\n"
        ).encode()

    payload = (
        event("my ")
        + event("secret")
        + event("-a")
        + b'data: {"choices":[{"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
    )
    for secret, error in [("secret-a", "session_leak"), ("secret-b", None)]:
        assert (
            await _validate_response(
                httpx.Response(200, content=payload).aiter_bytes(),
                {"model": "m", "max_tokens": 20},
                secret,
            )
            == error
        )


def test_padding_and_compaction_evidence():
    from spark_eval import _pi_child, history, pi, sandbox

    assert sessions.plan()[2].fixture != sessions.plan(32)[2].fixture

    def campaign(size):
        return Run(
            profile="demo",
            model="model",
            engine="generic",
            evaluator="test",
            settings={"padding_k": size},
            protocol="sessions-v1",
            attempts=sessions.plan(size),
        )

    assert history.matched(campaign(32), campaign(64)) == []
    events = [
        {"type": "compaction_start", "reason": "threshold"},
        {
            "type": "compaction_end",
            "reason": "threshold",
            "result": {
                "summary": "hidden",
                "tokensBefore": 30000,
                "estimatedTokensAfter": 5000,
                "usage": {
                    "input": 25000,
                    "cacheRead": 0,
                    "cacheWrite": 0,
                    "output": 50,
                    "reasoning": 10,
                },
            },
        },
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "ok"}],
                "stopReason": "stop",
                "usage": {
                    "input": 5000,
                    "cacheRead": 0,
                    "cacheWrite": 0,
                    "output": 5,
                    "reasoning": 2,
                },
            },
        },
        {"type": "agent_settled", "aborted": False},
    ]

    def outcome():
        raw = b"".join(
            f"{i * 10**9}\t{json.dumps(_pi_child._project(event))}\n".encode()
            for i, event in enumerate(events)
        )
        assert b"hidden" not in raw
        return pi._summarize(sandbox.Result(0, raw, b""), 0, 4)

    result = outcome()
    assert result.error is None
    assert result.metrics["threshold_before_answer"] == 1
    assert result.metrics["compaction_s"] == 1
    assert result.metrics["before_compaction_tokens"] == 30000
    assert result.metrics["after_compaction_estimate"] == 5000
    assert result.metrics["output_tokens"] == 55
    events[0]["reason"] = "overflow"
    assert "threshold_before_answer" not in outcome().metrics
    events[1].pop("result")
    assert outcome().error == "pi_compaction"


def test_threshold_location_matters():
    attempts = sessions.plan(64)
    for a in attempts:
        a.status = "pass"
    attempts[1].metrics["threshold_after_answer"] = 1
    attempts[4].metrics["threshold_after_answer"] = 1
    assert not sessions.verified_compaction(attempts)
    attempts[2].metrics["threshold_after_answer"] = 1
    assert sessions.verified_compaction(attempts)
    attempts[2].metrics.clear()
    attempts[4].metrics["threshold_before_answer"] = 1
    assert sessions.verified_compaction(attempts)
