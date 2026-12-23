import asyncio
import json

import httpx
import pytest

from spark_eval import stability
from spark_eval.config import Profile
from spark_eval.domain import Run

PROFILE = Profile(url="https://synthetic.invalid/v1", model="demo")


@pytest.fixture
def run():
    return Run(
        profile="test",
        engine="generic",
        model=PROFILE.model,
        protocol="stability-v1",
        evaluator="test",
        settings={},
        attempts=[],
    )


def event(**fields):
    return f"data: {json.dumps(fields)}\n\n".encode()


def reply(tokens=512, **delta):
    return httpx.Response(
        200,
        content=(
            event(choices=[{"delta": delta, "finish_reason": "stop"}])
            + event(choices=[], usage={"prompt_tokens": tokens, "completion_tokens": 8})
            + b"data: [DONE]\n\n"
        ),
    )


class Partial(httpx.AsyncByteStream):
    payload = closed = False

    async def __aiter__(self):
        yield event(choices=[{"delta": {"role": "assistant"}}])
        self.payload = True
        yield event(choices=[{"delta": {"content": "private"}}])
        pytest.fail("client did not cancel")

    async def aclose(self):
        self.closed = True


async def test_soak(run, monkeypatch):
    posts = []
    checkpoints = []
    cancelled = []
    active = 0

    async def endpoint(req):
        nonlocal active
        post = json.loads(req.content)
        posts.append(post)
        assert post["temperature"] == 0 and not post["chat_template_kwargs"]["enable_thinking"]
        if post["max_tokens"] == 512:
            cancelled.append(Partial())
            return httpx.Response(200, stream=cancelled[-1])
        if post["max_tokens"] == 16:
            assert "without any punctuation" in post["messages"][0]["content"]
            assert cancelled[-1].payload and cancelled[-1].closed
            return reply(content="READY" if len(cancelled) == 1 else "private")
        if "tools" in post:
            name = "read_file" if len(cancelled) == 1 else "bad"
            return reply(
                2048,
                tool_calls=[
                    {
                        "id": "call",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps({"path": "module_1.py"}),
                        },
                    }
                ],
            )
        active += 1
        await asyncio.sleep(0)
        assert active <= 2
        active -= 1
        long = len(post["messages"][0]["content"]) > 5000
        if long and len(cancelled) == 2:
            raise httpx.ReadError("private")
        return reply(8192 if long else 512, content="private")

    run.machine.update({"gpu_0_memory.free": 512, "gpu_1_memory.free": 256})
    monkeypatch.setattr(stability.inventory, "probe", lambda *args: "400\n240")

    def save():
        checkpoints.append([a.status for a in run.attempts])

    async with httpx.AsyncClient(transport=httpx.MockTransport(endpoint)) as client:
        await stability.stability(run, client, PROFILE, 3, save, 1.5)

    assert run.settings["recovery_prompt"] == "ready-v2"
    assert len(run.attempts) == len(posts) == 10
    assert len({p["messages"][0]["content"].splitlines()[0] for p in posts}) == 10
    assert checkpoints[0] == ["running"] + ["pending"] * 4
    assert checkpoints[-1] == ["pass"] * 6 + ["fail", "pass", "error", "fail"]
    assert run.attempts[1].metrics["recovery_s"] > 0
    assert "recovery_s" not in run.attempts[6].metrics
    assert run.attempts[8].error == "disconnect"
    assert not run.attempts[9].checks["valid_call"]
    assert all(a.request_hash for a in run.attempts)
    early, late = run.attempts[2::5]
    assert early.metrics["client_overlap_s"] > 0 and late.metrics["client_overlap_s"] > 0
    early.metrics.update(ttft_s=1, elapsed_s=2, e2e_tps=4)
    late.metrics.update(ttft_s=2, elapsed_s=4, e2e_tps=2)
    result = stability.summary(Run.model_validate_json(run.model_dump_json()))
    assert "Intentional client cancellations 2 · verified recoveries 1 · outstanding 1" in result
    assert "Unexpected failures 3" in result and "GPU 0 512 → 400, GPU 1 256 → 240" in result
    assert "| short | 0/1 → 0/1 | 1 | 1 → 2 | 2 → 4 | 4 → 2 |" in result
    assert "| edit | 0/1 → 1/1 | 0 | — | — | — |" in result
    assert "private" not in result + run.model_dump_json()
    late.metrics["output_tokens"] = 1
    assert "| short | 0/1 → 0/1 | 0 | — | — | — |" in stability.summary(run)


@pytest.mark.parametrize(
    "timeout,budget,error", [(0.03, 0.5, "timeout"), (2, 0.05, "budget_exhausted")]
)
async def test_stalled_recovery(run, timeout, budget, error):
    async def endpoint(req):
        cap = json.loads(req.content)["max_tokens"]
        if cap == 512:
            return httpx.Response(200, stream=Partial())
        if cap == 16:
            await asyncio.Event().wait()
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(endpoint)) as client:
        await stability.stability(run, client, PROFILE, timeout, lambda: None, budget)
    assert run.attempts[0].finish == "client_cancel"
    assert run.attempts[1].error == error
    assert run.attempts[1].metrics["elapsed_s"] > 0
    assert run.attempts[-1].error == ("http_error" if error == "timeout" else error)
    assert "outstanding 1" in stability.summary(run)


async def test_finished_before_cancellation(run):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: reply(content="READY"))
    ) as client:
        await stability.stability(run, client, PROFILE, 1, lambda: None, 0.5)
    assert run.attempts[0].error == "finished_before_cancel"
    assert "recovery_s" not in run.attempts[1].metrics
    assert "Intentional client cancellations 0" in stability.summary(run)
