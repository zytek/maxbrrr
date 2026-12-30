import json
from pathlib import Path

import httpx
import pytest

from maxbrrr import paired, parallel, peer_probe, pi, quality_budget, runner, workloads
from maxbrrr.config import Profile
from maxbrrr.domain import Attempt, Run


def test_matched_panel():
    first = parallel.plan(Path("."), "width-study", 1, 301)
    assert first == parallel.plan(Path("."), "width-study", 2, 301)
    assert first != parallel.plan(Path("."), "width-study", 2, 302)
    assert {x.case for x in first} == set(parallel.STUDY) and len(first) == 8
    for width, seed in [(3, 301), (1, None)]:
        with pytest.raises(ValueError):
            parallel.plan(Path("."), "width-study", width, seed)
    assert paired.fresh_options("width-study", 301, None, False)["unified"]
    assert peer_probe._endpoint("http://192.168.1.1:8000/v1").endswith("/chat/completions")


async def test_fixed_pairs_and_grades(tmp_path, monkeypatch):
    r = Run(
        profile="a",
        model="m",
        engine="generic",
        evaluator="test",
        settings={"timing": "pi-json-v1", "concurrency": 2, "quality_budget": "quality-v1"},
        protocol="width-study-v1",
        attempts=parallel.plan(Path("."), "width-study", 2, 301),
    )
    assert any(p.endswith("/first.wire.json") for p in runner.artifacts(r))
    later = []

    async def simulate(*args, only):
        later.append(only.case)
        only.status = "fail" if len(later) == 1 else "pass"
        only.metrics["requests"] = 1

    monkeypatch.setattr(parallel.tasks, "agent", simulate)
    async with httpx.AsyncClient() as client:
        await parallel.run(
            tmp_path, r, client, Profile(model="m", url="http://localhost/v1"), 10, lambda: None, 2
        )
    assert later == [a.case for a in r.attempts]
    assert parallel._scored_queue(r)
    r.attempts.pop()
    assert not parallel._scored_queue(r)


@pytest.mark.parametrize(
    ("engine", "field"),
    [
        ("vllm", "thinking_token_budget"),
        ("spark-cu", "thinking_budget"),
        ("generic", "thinking_budget_tokens"),
    ],
)
async def test_wire_allowances(monkeypatch, engine, field):
    body = {
        "model": "controlled",
        "stream": True,
        "messages": [{"role": "user", "content": "test"}],
        "max_tokens": 512,
    }
    canonical = pi._request(
        json.dumps(body).encode(), {"max_tokens": 32768, "thinking_budget_tokens": 24576}
    )
    quality_budget.wire_budget(canonical, engine)
    keys = {"thinking_budget_tokens", "thinking_budget", "thinking_token_budget"}
    assert keys.intersection(canonical) == {field}
    assert canonical[field] == 384
    assert quality_budget.reasoning_excess(canonical, {"reasoning_tokens": 389}) == 5
    seen = {}

    async def fake(http, url, payload, **kwargs):
        seen.update(payload)
        return workloads.Response()

    monkeypatch.setattr(workloads, "stream", fake)
    with quality_budget.direct_requests(True):
        async with httpx.AsyncClient() as client:
            await workloads.request(
                client,
                Profile(engine=engine, model="m", url="http://localhost/v1"),
                Attempt(case="direct"),
                {"chat_template_kwargs": {"enable_thinking": True}, "max_tokens": 32768},
                10,
            )
    assert keys.intersection(seen) == {field}
    assert seen[field] == 24576
    untouched = {"max_tokens": 128}
    quality_budget.wire_budget(untouched, engine)
    assert untouched == {"max_tokens": 128}


async def test_study_inputs_match_across_widths(tmp_path):
    from maxbrrr import history, replay

    def trial(width, seed):
        return Run(
            profile="a",
            model="m",
            engine="generic",
            evaluator="test",
            settings={"seed": seed, "concurrency": width},
            protocol="width-study-v1",
            attempts=parallel.plan(Path("."), "width-study", width, seed),
        )

    source = trial(1, 301)
    profile = Profile(model="m", url="http://127.0.0.1/v1")
    async with httpx.AsyncClient() as client:
        with await replay.prepare(tmp_path, source, None, client, profile):
            marker = workloads.marker(source.attempts[0].key)
        history.finish(tmp_path, source)
        second = trial(2, 301)
        with await replay.prepare(tmp_path, second, source.id, client, profile):
            assert workloads.marker(second.attempts[0].key) == marker
        with pytest.raises(replay.ReplayError):
            await replay.prepare(tmp_path, trial(2, 302), source.id, client, profile)
