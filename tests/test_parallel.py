import asyncio
import json
from pathlib import Path

import httpx
import pytest

from maxbrrr import history, intervals, parallel
from maxbrrr.config import Profile
from maxbrrr.domain import Attempt, Run


def campaign(suite, width):
    return Run(
        profile="demo",
        model="model",
        engine="generic",
        evaluator="test",
        settings={"concurrency": width},
        protocol=suite + "-v1",
        attempts=parallel.plan(Path("."), suite, width),
    )


def test_overlap():
    queue = [Attempt(case=x) for x in ("a", "b", "c", "d")]
    spans = {"a.1": [(10, 13), (15, 17)], "b.1": [(9, 12)], "c.1": [(11, 14)], "d.1": [(17, 18)]}
    assert parallel.annotate(queue, spans, 9) == 3
    assert queue[0].metrics["client_overlap_s"] == 3
    assert queue[0].metrics["dispatch_1_s"] == 6
    assert queue[-1].metrics["client_overlap_s"] == 0


async def simulate(tmp_path, suite, width):
    r = campaign(suite, width)

    async def stream(req):
        await asyncio.sleep(0.02)
        body = json.loads(req.content)
        text = body["messages"][0]["content"]
        content = {"content": "OK"}
        finish = "stop"
        if "tools" in body:
            path = "module_2.py" if "module_2.py" in text else "module_4.py"
            content = {
                "tool_calls": [
                    {
                        "id": "a",
                        "index": 0,
                        "type": "function",
                        "function": {"name": "read_file", "arguments": json.dumps({"path": path})},
                    }
                ]
            }
            finish = "tool_calls"
        usage = {
            "prompt_tokens": text.count("def item_") * 19 + (200 if "tools" in body else 68),
            "completion_tokens": 12,
            "prompt_tokens_details": {"cached_tokens": 0},
        }
        event = {
            "choices": [{"index": 0, "delta": content, "finish_reason": finish}],
            "usage": usage,
        }
        return httpx.Response(200, content="data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(stream)) as http:
        await parallel.run(
            tmp_path,
            r,
            http,
            Profile(model="model", url="http://localhost"),
            10,
            lambda: None,
            width,
        )
    return r


@pytest.mark.parametrize("width", [1, 2, 3, 4, 8])
async def test_fixed_queue(tmp_path, width):
    r = await simulate(tmp_path, "parallel-speed", width)
    assert len(r.attempts) == 16 and parallel.valid_queue(r)
    assert "generated tokens/s" in history.report(r)
    assert r.evidence["client_peak"] == width
    assert all(a.metrics["requests"] == 1 for a in r.attempts)
    assert r.duration_s >= max(a.metrics["last_request_s"] for a in r.attempts)
    r.attempts[1].flags.append("over_cap")
    assert not parallel.valid_queue(r)


async def test_load(tmp_path):
    a = await simulate(tmp_path, "foreground", 1)
    b = await simulate(tmp_path, "foreground", 2)
    assert parallel.valid_queue(a) and parallel.valid_queue(b)
    assert "tool median A" in history.compare(a, b)
    assert not history.matched(a, b)
    b.attempts[0].flags.append("off_target")
    assert "Foreground change unavailable" in history.compare(a, b)


async def test_agent_schedule(tmp_path, monkeypatch):
    async def job(root, run, p, timeout, save, *, only):
        if only.trial == 3:
            raise OSError("private")
        async with intervals.post(http, "http://local", {}) as response:
            response.raise_for_status()
        only.status = "pass"

    async def handle(req):
        await asyncio.sleep(0.02)
        return httpx.Response(200)

    monkeypatch.setattr(parallel.tasks, "agent", job)
    r = campaign("parallel-agent", 4)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        await parallel.run(
            tmp_path, r, http, Profile(model="model", url="http://localhost"), 10, lambda: None, 4
        )
    assert len(r.attempts) == 12 and r.evidence["client_peak"] == 4
    assert sum(a.error == "worker_setup" for a in r.attempts) == 3
    assert "private" not in r.model_dump_json()
    assert "validated tasks/hour" in history.report(r)


async def test_invalid_load_excludes_generic_timing(tmp_path):
    a = await simulate(tmp_path, "foreground", 2)
    b = a.model_copy(deep=True)
    b.attempts[0].status = "fail"
    report = history.compare(a, b)
    assert "invalid_queue" in report and "Foreground change unavailable" in report
    assert "+0.0%" not in report
    b.attempts[0].status = "pass"
    b.attempts[1].finish = "length"
    assert "Foreground change unavailable" in history.compare(a, b)


def test_mixed_queue_keeps_identical_work_across_widths():
    from maxbrrr import tasks

    queues = [campaign("mixed-agent", width).attempts for width in (1, 2, 3, 4)]
    assert queues[0] == queues[1] == queues[2] == queues[3]
    assert sorted(a.case for a in queues[0]) == sorted(tasks.CORE)
    for i in range(0, 16, 4):
        batch = queues[0][i : i + 4]
        assert len({a.case.split("-")[0] for a in batch}) == 4
        assert {a.case.split("-")[-1] for a in batch} == {"fix", "review", "clean", "investigation"}
