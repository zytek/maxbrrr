"""One recorded response per diagnostic. No Pi process, engine or tools needed."""

import json

import httpx
import pytest

from spark_eval import decisions, history, replay
from spark_eval.config import Profile
from spark_eval.domain import Run
from spark_eval.stream import Response


def call(name, args):
    return {
        "id": "next",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


@pytest.mark.parametrize("name", decisions._cases("trial"))
def test_accept_reference_reject_extra_call(name):
    d = decisions._cases("trial")[name]
    reply = Response(text=d.answer, finish="stop")
    if d.tool:
        for args in d.accepted:
            reply.calls = [call(d.tool, args)]
            assert all(decisions.grade(d, reply).values())
    assert all(decisions.grade(d, reply).values())
    reply.calls.append(call("write", {"path": "extra", "content": "unexpected"}))
    assert not all(decisions.grade(d, reply).values())


def test_independent_checks():
    cases = decisions._cases("trial")
    d = cases["exact-bytes"]
    expected = d.accepted[0]
    for content in [
        expected["content"].strip(),
        expected["content"].replace("λ", "l"),
        expected["content"].replace("  ", " "),
    ]:
        reply = Response(
            calls=[call("write", {**expected, "content": content})], finish="tool_calls"
        )
        checks = decisions.grade(d, reply)
        assert checks["tool"] and not checks["utf8_bytes"] and not checks["arguments"]
    change = cases["preserve-edit"]
    stale = change.messages[3]["tool_calls"]
    graded = decisions.grade(change, Response(calls=stale, finish="tool_calls"))
    assert graded["tool"] and not graded["arguments"]
    assert not decisions.grade(cases["recover-edit"], Response(calls=stale, finish="tool_calls"))[
        "tool"
    ]
    for raw in ['{"path":"worker.ini","offset":true}', '{"path":"x","path":"worker.ini"}']:
        read = call("read", {})
        read["function"]["arguments"] = raw
        checks = decisions.grade(cases["recover-edit"], Response(calls=[read], finish="tool_calls"))
        assert checks["tool"] and not checks["arguments"]


async def test_fixed_history_keeps_failures_and_replays(tmp_path):
    profile = Profile(model="fixture", url="http://stub/v1", reasoning="low", sampling={"seed": 17})
    rows = decisions.plan()
    assert len(rows) == len({a.fixture for a in rows}) == 8
    captures = []

    def respond(req):
        i = len(captures) % len(rows)
        captures.append(req.content)
        body = json.loads(req.content)
        assert [t["function"]["name"] for t in body["tools"]] == ["read", "bash", "edit", "write"]
        assert body["reasoning_effort"] == "low" and body["seed"] == 17
        assert body["max_tokens"] == 2048
        if i == 0:
            return httpx.Response(503)
        if i == 1:
            delta = {"content": "wrong"}
        else:
            tag = body["messages"][0]["content"].split("λ ")[1].split()[0] if i == 2 else "unused"
            d = decisions._cases(tag)[rows[i].case]
            delta = (
                {"tool_calls": [call(d.tool, d.accepted[0])]} if d.tool else {"content": d.answer}
            )
        events = [
            {"choices": [{"delta": delta}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        ]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join("data: " + json.dumps(e) + "\n\n" for e in events) + "data: [DONE]\n\n",
        )

    parent = None
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        for _ in range(2):
            run = Run(
                profile="fixture",
                engine="generic",
                model="fixture",
                protocol="tool-decisions-v1",
                evaluator="test",
                settings={"timeout_s": 60, "seed": 17},
                attempts=decisions.plan(),
            )
            with await replay.prepare(tmp_path, run, parent, http, profile):
                await decisions.run(run, http, profile, 60, lambda: None)
            assert [a.status for a in run.attempts] == ["error", "fail"] + ["pass"] * 6
            assert "worker.ini" not in run.model_dump_json()
            history.finish(tmp_path, run)
            parent = run.id
    assert captures[:8] == captures[8:]
