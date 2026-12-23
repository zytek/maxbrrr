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
    from spark_eval.pi import leaked

    def event(value):
        return (
            "data: " + json.dumps({"choices": [{"delta": {"reasoning_content": value}}]}) + "\n\n"
        ).encode()

    payload = event("my ") + event("secret") + event("-a") + b"data: [DONE]\n\n"
    assert await leaked(payload, "secret-a")
    assert not await leaked(payload, "secret-b")
