"""Offline repository concurrency, allowance and reporting regressions."""

import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

from maxbrrr import (
    cli,
    config,
    hard,
    history,
    intervals,
    paired,
    pi,
    quality_budget,
    replay,
    tasks,
    test_quality,
)


@pytest.mark.parametrize(
    "effort,deadline,cap,thinking,requests",
    [
        ("low", 1200, 32768, 24576, 96),
        ("high", 1200, 32768, 24576, 96),
        ("xhigh", 1200, 32768, 24576, 96),
    ],
)
async def test_fixed_pi_budget(tmp_path, monkeypatch, effort, deadline, cap, thinking, requests):
    checked = asyncio.Event()

    async def bridge(socket, http, url, fixed, *args):
        assert fixed["max_tokens"] == cap and fixed["thinking_budget_tokens"] == thinking
        body = {
            "model": "controlled",
            "stream": True,
            "messages": [{"role": "user", "content": "test"}],
            "reasoning_effort": effort,
            "max_tokens": cap * 2,
            "thinking_budget_tokens": cap * 2,
        }
        forwarded = pi._request(json.dumps(body).encode(), fixed)
        assert forwarded["max_tokens"] == cap and forwarded["thinking_budget_tokens"] == thinking
        body["max_tokens"] = 1024
        assert pi._request(json.dumps(body).encode(), fixed)["thinking_budget_tokens"] == 768
        (record,) = http.event_hooks["request"]
        req = httpx.Request("POST", url, content=b"")
        for _ in range(requests):
            await record(req)
        with pytest.raises(pi._RequestLimit):
            await record(req)
        checked.set()

    async def sandbox(work, command, *, timeout, extra_ro, **kw):
        assert timeout == deadline
        provider = json.loads((extra_ro["/control"] / "provider").read_text())
        assert provider["models"][0]["maxTokens"] == cap
        await asyncio.wait_for(checked.wait(), 2)

    monkeypatch.setattr(pi, "_bridge", bridge)
    monkeypatch.setattr(pi.sandbox, "run", sandbox)
    monkeypatch.setattr(pi, "_summarize", lambda *a: None)
    await pi.run_pi(
        tmp_path,
        "case",
        url="http://test",
        model="model",
        context=262144,
        reasoning=effort,
        timeout=deadline,
        unified=True,
    )


def test_cli_runs_two_isolated_jobs_and_replays(tmp_path, monkeypatch):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/test.toml").write_text(
        'model="demo"\nurl="http://localhost/v1"\nreasoning="xhigh"\ncontext=262144\n'
    )
    seen = set()
    active = 0
    peak = 0

    async def discover(*args):
        return {"context": 262144, "thinking_budget": 13927}

    async def ready(*args):
        return True

    async def handle(req):
        await asyncio.sleep(0.01)
        return httpx.Response(200)

    async def run(work, prompt, **kwargs):
        nonlocal active, peak
        assert kwargs["timeout"] == 1200 and kwargs["unified"]
        assert work.is_dir() and work not in seen
        seen.add(work)
        active += 1
        peak = max(active, peak)
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http,
            intervals.post(http, "http://test", {}),
        ):
            pass
        active -= 1
        return pi.PiResult(
            None, {"input_tokens": 10, "output_tokens": 20, "cached_tokens": 0}, "", b""
        )

    async def grade(a, src, work, folder):
        assert work in seen and work.parent == folder
        a.status = "pass"

    monkeypatch.setattr(config, "discover", discover)
    monkeypatch.setattr(tasks, "ready", ready)
    monkeypatch.setattr(test_quality, "dependencies", dict)
    monkeypatch.setattr(pi, "run_pi", run)
    monkeypatch.setattr(hard, "grade", grade)
    monkeypatch.setattr(config, "pi_version", lambda: "demo")
    runner = CliRunner()

    def invoke(args):
        return runner.invoke(cli.app, ["--root", str(tmp_path), *args, "-p", "test"])

    result = invoke(["run", "repository-hard", "--concurrency", "2", "--seed", "101"])
    assert result.exit_code == 0, (result.exception, result.output)
    (path,) = (tmp_path / "results").glob("*.json")
    r = history.read(tmp_path, path.stem)
    assert len(seen) == 12 and peak == 2 and r.evidence["client_peak"] == 2
    assert [a.case for a in r.attempts] == list(hard.CASES)
    assert all(a.cap == 32768 for a in r.attempts)
    assert (
        "Recipe changes" in result.output
        and "13,927" in result.output
        and "24,576" in result.output
    )
    assert "validated tasks/hour" in result.output
    from maxbrrr import parallel

    partial = r.model_copy(deep=True)
    miss = partial.attempts[0]
    miss.status, miss.error = "fail", "requirements"
    assert parallel.valid_queue(partial)
    assert "11/12 passed" in parallel.summary(partial)
    assert "Exclude from rankings" not in parallel.summary(partial)
    assert not any(history.timing_exclusions(r, partial, history.matched(r, partial)).values())
    miss.error = "pi_timeout"
    miss.flags.append("missing_usage")
    assert parallel.valid_queue(partial)
    miss.status, miss.error = "error", "grader_error"
    assert not parallel.valid_queue(partial)
    assert "validated tasks/hour" not in parallel.summary(partial)
    partial.attempts.pop(0)
    assert not parallel.valid_queue(partial)
    opts = paired.replay_options(tmp_path, r.id)
    assert opts["concurrency"] == 2 and opts["timeout"] == 1200
    assert invoke(["replay", r.id]).exit_code == 0
    assert len(seen) == 24
    for key in ("pi_request_limit", "thinking_budget_tokens", "concurrency"):
        other = r.model_copy(deep=True)
        other.settings[key] = 1
        assert not history.matched(r, other)
        with pytest.raises(replay.ReplayError):
            replay._options(tmp_path, other, replay.load(tmp_path, r))
    assert invoke(["run", "repository-hard", "--concurrency", "4"]).exit_code == 2
    assert (
        invoke(["run", "repository-hard", "--concurrency", "2", "--timeout", "600"]).exit_code == 2
    )
    assert invoke(["run", "journey", "--concurrency", "2"]).exit_code == 2


def test_reject_short_context():
    with pytest.raises(ValueError):
        quality_budget.check_context(65536)
