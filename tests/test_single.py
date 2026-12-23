import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from spark_eval import config, efficiency, grading, history, pi, sandbox, single
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run


def test_frozen_plan():
    coding = single.plan("single-coding", 2, 123)
    assert len(coding) == 14 and coding[1].family == coding[4].family == "window"
    assert coding[5].cache == "reuse"
    assert coding[1].fixture != coding[4].fixture
    cases = single.cases()
    full = cases["single-repair-full"]
    assert full[:4] == cases["single-repair"] == ["pages", "chunks", "settings", "paths"]
    assert len(full) == len(set(full)) == 16
    assert full[:8] == cases["single-repair-standard"]
    variants = single.plan("single-repair-variants", 1, 100)
    assert [a.family for a in variants] == ["pages", "chunks"] * 2
    for bad in ["0", "257", "1,1", "x"]:
        with pytest.raises(ValueError):
            single.plan("context-curve", 1, 4096, bad)


@pytest.mark.parametrize(
    ("code", "fmt", "execution", "strict"),
    [
        ("x=2", "bare", "pass", True),
        (" x=2", "bare", "syntax", False),
        ("```python\nx=2", "unclosed", "pass", False),
        ("Here\n```py\nx=2\n```", "prose", "pass", False),
        ("```python\nx=2\n```\n```py\nx=3\n```", "ambiguous", "skipped", False),
        ("x=3", "bare", "assertion", False),
        ("exit()", "bare", "runtime", False),
        ("import os;os._exit(0)", "bare", "aborted", False),
        ("", "empty", "skipped", False),
        (
            "from __future__ import annotations\nimport dataclasses\n@dataclasses.dataclass\nclass Example:\n    x:int=1\nx=2",
            "bare",
            "pass",
            True,
        ),
    ],
)
async def test_grading(code, fmt, execution, strict):
    a = Attempt(case="demo", finish="stop")
    await grading.grade(a, code, "assert x==2")
    assert a.outcomes["formatting"] == fmt
    assert a.outcomes["execution"] == execution
    assert a.checks == {"functional": execution == "pass", "strict": strict}


async def test_derived_result_and_missing_data(tmp_path):
    a = single.plan("single-coding", 1, 512)[0]
    a.finish = "stop"
    a.status = "fail"
    a.metrics = {"elapsed_s": 12.5}
    body = "```python\ndef merge(xs):\n    out=[]\n    for x,y in sorted(xs):\n        if out and x<=out[-1][1]:out[-1]=(out[-1][0],max(out[-1][1],y))\n        else:out.append((x,y))\n    return out"
    a.answer_hash = grading.sha(body)
    r = Run(
        profile="p",
        model="m",
        engine="generic",
        evaluator="test",
        protocol="single-coding-v1",
        settings={},
        attempts=[a],
    )
    path = grading.answer_path(tmp_path, r, a)
    history.atomic(path, body)
    history.finish(tmp_path, r)
    new = await grading.regrade(tmp_path, r)
    assert new.parent == r.id and new.attempts[0].status == "pass"
    assert new.attempts[0].metrics["elapsed_s"] == 12.5
    assert "verdict_changed" in new.attempts[0].flags and not new.attempts[0].checks["strict"]
    assert history.read(tmp_path, r.id) == r and a.status == "fail"
    path.write_text("changed")
    bad = await grading.regrade(tmp_path, r)
    assert bad.attempts[0].status == "error" and bad.attempts[0].error == "missing_answer"
    a.fixture = "oops"
    with pytest.raises(ValueError):
        await grading.regrade(tmp_path, r)


def test_engine_maps():
    p = config.Profile(model="qwen4", url="http://localhost", engine="ninfer")
    assert single.effort(p, "medium") == "high"
    p.engine = "hibana"
    assert single.effort(p, "medium") == "low"
    p.engine = "vllm"
    assert single.effort(p, "medium") is None
    p.model = "qwen3.8-flash-next"
    assert single.effort(p, "medium") == "medium"
    assert (
        config.conflicts(p, {"reasoning": "medium", "mapped_effort": "low"}, {"reasoning": "low"})
        == []
    )


@pytest.fixture
def peer(tmp_path, monkeypatch):
    (tmp_path / "profiles").mkdir()
    profile = Path("profiles/vllm-qwen4-dec.toml").read_text()
    (tmp_path / "profiles" / "demo.toml").write_text(profile)
    calls = []

    def handler(req):
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen4", "max_model_len": 32768}]})
        if req.url.path == "/tokenize":
            return httpx.Response(200, json={"count": 896})
        if req.method == "GET":
            return httpx.Response(404)
        body = json.loads(req.content)
        calls.append(body)
        content = body["messages"][0]["content"]
        answer = "def double(x):return x*2" if "double(x)" in content else ""
        if "Implement version()" in content:
            answer = "def version():return (47,19,83)"
        if "Implement label()" in content:
            answer = "def label():return '47.19.83'"
        payload = {
            "choices": [{"finish_reason": "stop", "delta": {"content": answer}}],
            "usage": {
                "completion_tokens": 12,
                "prompt_tokens": 1024 if "label()" not in content else 5,
            },
        }
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content="data: " + json.dumps(payload) + "\n\ndata: [DONE]\n\n",
        )

    monkeypatch.setattr(
        config, "client", lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(config, "machine", dict)
    return calls


def invoke(tmp_path, *args):
    return CliRunner().invoke(
        app, ["--root", str(tmp_path), *args, "--profile", "demo"], catch_exceptions=False
    )


def test_curve(tmp_path, peer):
    result = invoke(tmp_path, "run", "context-curve", "--sizes", "1,32", "--telemetry")
    assert result.exit_code == 1
    assert len(peer) == 5
    r = history.read(tmp_path, next((tmp_path / "results").glob("*.json")).stem)
    assert r.warmup.status == "pass"
    assert r.machine["telemetry_version"] == 1
    assert r.attempts[0].status == "pass"
    assert r.attempts[1].checks["functional"] and r.attempts[1].error == "size_unverified"
    assert all(a.error == "capacity_exceeded" for a in r.attempts[4:])
    assert len({b["messages"][0]["content"].split(single.INSTRUCTION)[0] for b in peer[1:]}) == 1
    assert "None in a patch dict" not in peer[4]["messages"][0]["content"]
    assert "return (47,19,83)" not in result.output


def test_sweep(tmp_path, peer):
    result = invoke(tmp_path, "sweep", "reasoning", "--levels", "medium,off,xhigh")
    assert result.exit_code == 1
    assert "medium skipped" in result.output
    assert len(peer) == 10
    assert peer[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert peer[5]["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_effort": "xhigh"}
    assert peer[1]["messages"] == peer[6]["messages"]
    assert peer[1]["temperature"] == 0.6 and peer[1]["seed"] == 42
    result = invoke(tmp_path, "sweep", "budget", "--limits", "8,128")
    assert result.exit_code == 1 and "conflicts context, limit" in result.output
    assert [peer[i]["max_tokens"] for i in (10, 15)] == [8, 128]
    assert len(list((tmp_path / "reports").glob("sweep-*.md"))) == 2


def test_costs_include_failures():
    rows = [
        Attempt(
            case=str(i),
            status=status,
            finish="stop",
            metrics={"output_tokens": 10, "reasoning_tokens": 8, "elapsed_s": 12.5},
        )
        for i, status in enumerate(("pass", "fail"))
    ]
    assert "80.0% | 25.00 | 20.00 | 16.00" in efficiency.table([("demo", rows)])
    rows[0].outcomes["transport"] = "disconnect"
    assert efficiency.total(rows, "output_tokens") is None
    assert efficiency.total(rows, "elapsed_s") == 25


def test_pi_recovery_metrics():
    def message(reason, n):
        return {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "done"}],
                "stopReason": reason,
                "usage": {"reasoning": n, "output": n + 2},
            },
        }

    events = [message("toolUse", 3)]
    for key in ("first", "second"):
        events.extend(
            [
                {
                    "type": "tool_execution_start",
                    "toolCallId": key,
                    "toolName": "bash",
                    "args": {"command": "pytest -q"},
                },
                {"type": "tool_execution_end", "toolCallId": key, "isError": key == "first"},
                message("toolUse" if key == "first" else "stop", 4),
            ]
        )
    events.append({"type": "agent_settled", "aborted": False})
    lines = b"".join(
        f"{i * 10**9}\t{json.dumps(event)}\n".encode() for i, event in enumerate(events)
    )
    m = pi._summarize(sandbox.Result(0, lines, b""), 0, 10).metrics
    assert m["first_useful_s"] == 4 and m["before_tool_reasoning"] == 7
    assert m["after_failure_reasoning"] == 8 and m["repeated_bash"] == 1


def test_decimal_context_targets():
    assert single.context_targets("4,50000t,100000t") == [4096, 50000, 100000]
    with pytest.raises(ValueError):
        single.context_targets("4,4096t")
    a = single.plan("context-curve", 1, 4096, "50000t")[0]
    assert a.case == "context-at-50000t" and a.target == 50000


def test_dec_profiles(tmp_path, peer):
    for profile, level in (("vllm-ornith-dec", "template"), ("sglang-radix-dec", "medium")):
        _name, p = config.load_profile(Path("."), profile, None, None)
        assert p.reasoning == level
    path = tmp_path / "profiles/demo.toml"
    path.write_text(path.read_text().replace('reasoning = "high"', 'reasoning = "template"'))
    invoke(tmp_path, "run", "single-coding")
    r = history.read(tmp_path, next((tmp_path / "results").glob("*.json")).stem)
    assert all("failed_prefix" in a.flags for a in r.attempts[-2:])
    assert len(peer) == 8
    assert peer[0]["chat_template_kwargs"] == {"enable_thinking": True}
    prefix = peer[-1]["messages"][0]["content"].split(single.INSTRUCTION)[0]
    assert prefix.count("def helper_") == 650
    assert all(m["messages"][0]["content"].startswith(prefix) for m in peer[-3:])
    assert all(m["messages"][0]["content"].startswith(single.INSTRUCTION) for m in peer[:5])


async def test_interrupted_grader(tmp_path, peer, monkeypatch):
    import asyncio

    async def cancel(a, *args, **kwargs):
        if a.case == "warmup":
            a.status = "pass"
            return
        raise asyncio.CancelledError

    monkeypatch.setattr(grading, "grade", cancel)
    _, p = config.load_profile(tmp_path, "demo", None, None)
    r = Run(
        profile="demo",
        model="model",
        engine="generic",
        evaluator="test",
        protocol="single-coding-v1",
        settings={"limit": 512, "mapped_effort": "off"},
        attempts=single.plan("single-coding", 1, 512),
    )
    async with config.client(10) as client:
        with pytest.raises(asyncio.CancelledError):
            await single.run(tmp_path, r, client, p, 10, lambda: None)
    history.finish(tmp_path, r)
    assert history.read(tmp_path, r.id).attempts[0].status == "interrupted"


def test_cache_change_keeps_outcomes_only():
    a = single.plan("single-coding", 1, 512)[0]
    a.status = "pass"
    a.metrics.update(input_tokens=500, output_tokens=200, elapsed_s=2, cached_tokens=0)
    x = Run(
        profile="demo",
        model="model",
        engine="generic",
        evaluator="test",
        protocol="single-coding-v1",
        settings={},
        attempts=[a],
    )
    y = x.model_copy(deep=True)
    y.attempts[0].metrics.update(output_tokens=400, elapsed_s=4)
    assert "Paired successful wall-time change" in history.compare(x, y)
    y.attempts[0].metrics.update(cached_tokens=400)
    report = history.compare(x, y)
    assert "Both passed 1" in report and "reuse_fraction_changed" in report
    assert "Paired successful wall-time change" not in report and "+100.0%" not in report


@pytest.mark.parametrize("size", [1024, 32768, 122880, 245760, 262144])
def test_curve_without_tokenizer(size):
    import asyncio

    async def simulate():
        def missing(request):
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(missing)) as http:
            p = config.Profile(engine="ninfer", url="http://localhost/v1", model="qwen4")
            return await single.calibrate(http, p, size)

    prefix, flag = asyncio.run(simulate())
    assert flag == "estimated_prefix"
    lines = prefix.count("def transform_")
    predicted = 64 + sum(17 + 2 * len(str(i)) for i in range(lines))
    assert abs(predicted - (size - 128)) < 32
