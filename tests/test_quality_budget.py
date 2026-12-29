"""Offline usage boundaries for shared quality allowances."""

import json

import httpx
import pytest

from maxbrrr import history, pi, quality_budget, sandbox
from maxbrrr.domain import Attempt, Run


def record(suite, agent, attempts):
    return Run(
        profile="test",
        engine="generic",
        model="demo",
        evaluator="offline",
        protocol=suite + "-v1",
        settings=quality_budget.settings(agent=agent),
        evidence={"thinking_budget": 12288},
        attempts=attempts,
    )


def test_agent_passes_within_beyond_unknown_and_failed():
    base = {
        "exit_s": 600,
        "bridge_requests": 64,
        "output_tokens": 99000,
        "max_reply_output_tokens": 16384,
        "max_reply_reasoning_tokens": 12288,
    }
    attempts = [
        Attempt(case="at", status="pass", metrics=base),
        Attempt(
            case="beyond",
            status="pass",
            metrics=dict(
                base,
                exit_s=600.01,
                bridge_requests=65,
                max_reply_output_tokens=16385,
                max_reply_reasoning_tokens=12289,
            ),
        ),
        Attempt(
            case="partial",
            status="pass",
            metrics=dict(base, max_reply_reasoning_tokens_incomplete=1),
        ),
        Attempt(case="failed", status="fail", metrics=dict(base, bridge_requests=65)),
        Attempt(case="blocked", status="error", error="missing_prerequisite"),
    ]
    run = record("repository-hard", True, attempts)
    quality_budget.track(run)
    assert [a.metrics.get("previous_limits_exceeded") for a in attempts] == [0, 1, None, 1, None]
    assert not attempts[-1].metrics
    assert attempts[1].status == "pass" and attempts[3].status == "fail"
    text = history.report(run)
    assert "3/5, 2 confirmed within 600 s" in text
    assert "1 within, 1 exceeded, 1 unknown" in text
    assert "beyond.1 (pass) exceeded previous time, requests, output, reasoning" in text
    assert "failed.1 (fail) exceeded previous requests" in text


@pytest.mark.parametrize(
    "suite,seconds,cap",
    [
        ("agent-probe", 90, 2048),
        ("tool-decisions", 90, 2048),
        ("single-repair-quick", 600, 8192),
        ("application-single", 600, 32768),
    ],
)
def test_direct_comparisons(suite, seconds, cap):
    a = Attempt(
        case="direct",
        status="pass",
        metrics={"elapsed_s": seconds, "output_tokens": cap, "reasoning_tokens": 1000},
    )
    run = record(suite, False, [a])
    run.evidence["previous_reasoning_limit"] = 1000
    quality_budget.track(run)
    assert a.metrics["previous_limits_exceeded"] == 0
    assert "previous_requests_exceeded" not in a.metrics
    a.metrics.update(elapsed_s=seconds + 1, output_tokens=cap + 1, reasoning_tokens=1001)
    quality_budget.track(run)
    assert all(a.metrics[f"previous_{k}_exceeded"] == 1 for k in ("time", "output", "reasoning"))


def test_no_claim_when_reasoning_allowance_missing():
    a = Attempt(
        case="direct",
        status="pass",
        metrics={"elapsed_s": 1, "output_tokens": 42, "reasoning_tokens": 12},
    )
    run = record("single-repair-quick", False, [a])
    quality_budget.track(run)
    assert a.metrics["previous_limits_exceeded"] is None
    assert a.metrics["previous_time_exceeded"] == 0
    assert run.evidence["previous_reasoning_limit"] is None


async def test_peak_usage_from_stream_with_a_missing_counter():
    coverage = pi._Coverage()
    for output, thinking in ((12000, 11000), (15000, 6000), (1000, None)):
        usage = {"completion_tokens": output}
        if thinking:
            usage["completion_tokens_details"] = {"reasoning_tokens": thinking}
        event = {"choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}], "usage": usage}
        payload = "data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n"
        blocks = httpx.Response(200, content=payload).aiter_bytes(chunk_size=7)
        assert (
            await pi._validate_response(
                blocks,
                {"model": "m", "max_tokens": 32768},
                None,
                coverage.missing,
                peaks=coverage.peaks,
            )
            is None
        )
        coverage.validated += 1
    result = pi._summarize(
        sandbox.Result(1, b"", b""), 0, 100, sent=[b"a", b"b", b"c"], coverage=coverage
    )
    assert result.metrics["max_reply_output_tokens"] == 15000
    assert result.metrics["max_reply_reasoning_tokens"] == 11000
    assert result.metrics["max_reply_reasoning_tokens_incomplete"] == 1
    a = Attempt(case="session", status="error", metrics=result.metrics)
    run = record("sessions", True, [a])
    quality_budget.track(run)
    assert a.metrics["previous_time_exceeded"] == 1
    assert a.metrics["previous_output_exceeded"] == 0
    assert a.metrics["previous_reasoning_exceeded"] is None
    run.evidence["previous_reasoning_limit"] = 10000
    quality_budget.track(run)
    assert a.metrics["previous_reasoning_exceeded"] == 1


def test_original_runs_unchanged():
    r = record("full", True, [Attempt(case="a", status="pass", metrics={"exit_s": 700})])
    r.settings.clear()
    old = r.model_dump()
    quality_budget.track(r)
    assert r.model_dump() == old


@pytest.mark.parametrize("output,thinking", [(32769, 5), (32768, 24577)])
async def test_reply_overruns_and_control_tokens(monkeypatch, output, thinking):
    from maxbrrr import workloads
    from maxbrrr.config import Profile
    from maxbrrr.stream import Response

    async def simulated(*args, **kwargs):
        return Response(metrics={"output_tokens": output, "reasoning_tokens": thinking})

    monkeypatch.setattr(workloads, "stream", simulated)
    p = Profile(model="m", url="http://127.0.0.1:8000/v1")
    a = Attempt(case="direct")
    body = {"max_tokens": 32768, "chat_template_kwargs": {"enable_thinking": True}}
    with quality_budget.direct_requests(True):
        async with httpx.AsyncClient() as http:
            response = await workloads.request(http, p, a, body, 10)
    r = record("tool-decisions", False, [a])
    quality_budget.track(r)
    if output > 32768:
        assert response.error == "over_cap" and a.status == "error" and "limit" in r.conflicts
    else:
        assert response.error is None and "reasoning_count_excess" in r.conflicts
        assert a.metrics["max_reply_reasoning_excess"] == 1
    usage = {
        "completion_tokens": output,
        "completion_tokens_details": {"reasoning_tokens": thinking},
    }
    event = {"choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}], "usage": usage}
    blocks = httpx.Response(
        200, content="data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n"
    ).aiter_bytes()
    peaks = {}
    error = await pi._validate_response(
        blocks, dict(body, model="m", thinking_budget_tokens=24576), None, peaks=peaks
    )
    if output > 32768:
        assert error == "pi_over_cap"
    else:
        assert error is None and peaks["reasoning_excess"] == 1
