"""Simulated SSE, including byte fragmentation, coalescing and malformed peers."""

import asyncio
import json

import httpx
import pytest

from spark_eval.stream import stream

DONE = b"data: [DONE]\n\n"
URL = "http://example.test/v1/chat/completions"
PAYLOAD = {"model": "demo", "stream": True, "stream_options": {"include_usage": True}}


def event(**fields):
    return f"data: {json.dumps(fields, ensure_ascii=False)}\n\n".encode()


def delta(finish=None, usage=None, **fields):
    return event(choices=[{"delta": fields, "finish_reason": finish}], usage=usage, model="demo")


@pytest.fixture
def replay(monkeypatch):
    now = 0.0
    monkeypatch.setattr("spark_eval.stream.perf_counter", lambda: now)

    async def run(*reads, status=200):
        class Body(httpx.AsyncByteStream):
            async def __aiter__(self):
                nonlocal now
                for when, block in reads:
                    now = when
                    if isinstance(block, BaseException):
                        raise block
                    yield block

        def serve(request):
            assert request.method == "POST" and request.url == URL
            assert json.loads(request.content) == PAYLOAD
            return httpx.Response(status, stream=Body())

        async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
            return await stream(client, URL, PAYLOAD)

    return run


async def test_fragments_and_cumulative_usage(replay):
    first = delta(reasoning_content="α", usage={"completion_tokens": 1})
    first = first.replace(b", ", b",\r\ndata: ", 1).replace(b"\n\n", b"\r\n\r\n")
    usage = {
        "prompt_tokens": 93,
        "completion_tokens": 3,
        "total_tokens": 96,
        "prompt_tokens_details": {"cached_tokens": 24},
        "completion_tokens_details": {"reasoning_tokens": 2},
    }
    result = await replay(
        (0.1, b": keepalive\r\n\r\n" + delta(role="assistant", content="")),
        (0.2, event(choices=[], usage={"prompt_tokens": 93, "completion_tokens": 0})),
        *((0.3, first[i : i + 1]) for i in range(len(first))),
        (0.4, delta(reasoning="β", usage={"completion_tokens": 2})),
        (0.5, delta(content="yes", usage=usage)),
        (1.0, delta("stop")),
        (2.0, event(choices=[], usage=usage, timings={"draft_n": 5, "draft_n_accepted": 2})),
        (3.0, DONE),
    )
    assert result.error is None and result.finish == "stop"
    assert result.text == "yes" and result.reasoning == "αβ"
    m = result.metrics
    assert m["ttft_s"] == m["reasoning_s"] == 0.3
    assert m["visible_s"] == m["last_payload_s"] == 0.5
    assert m["tool_s"] is None
    assert m["max_gap_s"] == pytest.approx(0.1)
    assert m["elapsed_s"] == 3.0
    assert m["input_tokens"] == 93 and m["cached_tokens"] == 24
    assert m["output_tokens"] == 3 and m["reasoning_tokens"] == 2
    assert m["draft_tokens"] == 5 and m["accepted_draft_tokens"] == 2
    assert m["decode_tps"] == pytest.approx(10)
    assert m["e2e_tps"] == 1


async def test_parallel_tool_fragments(replay):
    def tool(index, name="", args="", **fields):
        return {"index": index, "function": {"name": name, "arguments": args}, **fields}

    result = await replay(
        (1, delta(tool_calls=[tool(0, "re", id="a", type="function"), tool(1, "other")])),
        (2, delta(tool_calls=[tool(0, "ad", '{"x":'), tool(1, args="{}")])),
        (3, delta("tool_calls", tool_calls=[tool(0, args="1}")])),
        (4, DONE),
    )
    assert result.error is None and result.finish == "tool_calls"
    assert result.calls[0] == {
        "id": "a",
        "type": "function",
        "function": {"name": "read", "arguments": '{"x":1}'},
    }
    assert result.calls[1]["function"] == {"name": "other", "arguments": "{}"}
    assert result.metrics["ttft_s"] == 1 and result.metrics["tool_s"] == 2
    assert result.metrics["visible_s"] is None
    assert result.metrics["output_tokens"] is result.metrics["e2e_tps"] is None


async def test_bad_arguments_reach_grader(replay):
    call = {"function": {"name": "read", "arguments": "{"}}
    result = await replay((1, delta("tool_calls", tool_calls=[call]) + DONE))
    assert result.error is None and result.calls == [call]
    assert result.metrics["tool_s"] is None


async def test_buffered_511_plus_one(replay):
    result = await replay(
        (1, delta(content=" a" * 511, usage={"completion_tokens": 511})),
        (1.01, delta("length", content=" b", usage={"completion_tokens": 512})),
        (2, DONE),
    )
    assert result.error is None and result.finish == "length"
    assert result.metrics["estimated_tps"] == pytest.approx(51100)
    assert result.metrics["decode_tps"] is None
    assert result.metrics["e2e_tps"] == 256
    assert result.metrics["first_payload_tokens"] == 511


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        ([(1, delta(content="a")), (2, delta(content="b")), (3, delta(content="c"))], 1),
        ([(1, delta(content="a") + delta(content="b")), (3, delta(content="c"))], None),
        (
            [
                (1, delta(content="a", usage={"completion_tokens": 2})),
                (2, delta(content="b")),
                (3, delta(content="c")),
            ],
            None,
        ),
    ],
)
async def test_final_only_counts_and_alignment(replay, reads, expected):
    result = await replay(*reads, (4, delta("stop", {"completion_tokens": 3}) + DONE))
    assert result.error is None and result.metrics["estimated_tps"] == 1
    assert result.metrics["decode_tps"] == expected


async def test_stale_output_counter(replay):
    result = await replay(
        (1, delta(content="yes", usage={"completion_tokens": 1, "prompt_tokens": 2})),
        (2, delta("stop", content="!") + DONE),
    )
    assert result.error is None and result.metrics["input_tokens"] == 2
    assert result.metrics["output_tokens"] is result.metrics["decode_tps"] is None


@pytest.mark.parametrize(
    "usage",
    [
        {"completion_tokens": "1"},
        {"completion_tokens": -1},
        {"completion_tokens": False},
        {"completion_tokens": 1, "reasoning_tokens": 2},
        {"completion_tokens": 2, "prompt_tokens": 1, "total_tokens": 4},
        {"completion_tokens": 0},
        {"prompt_tokens": 3},
        {"prompt_tokens": 2, "prompt_tokens_details": {"cached_tokens": 3}},
    ],
)
async def test_invalid_usage(replay, usage):
    result = await replay(
        (1, delta(content="x", usage={"completion_tokens": 1, "prompt_tokens": 2})),
        (2, delta("stop", usage, content="y") + DONE),
    )
    assert result.error == "invalid_usage"
    assert result.metrics["decode_tps"] is result.metrics["e2e_tps"] is None


@pytest.mark.parametrize(
    ("block", "error"),
    [
        (httpx.ReadTimeout("private"), "timeout"),
        (httpx.RemoteProtocolError("private"), "disconnect"),
        (httpx.ConnectError("private"), "transport_error"),
        (delta("stop"), "disconnect"),
        (DONE, "malformed"),
        (b"data: private\n\n", "malformed"),
        (b"data: \xff\n\n", "malformed"),
        (event(choices=[{"delta": {"tool_calls": "private"}}]), "malformed"),
        (event(choices=[{"delta": {"content": []}}]), "malformed"),
        (event(error={"message": "private"}), "server_error"),
        (event(model="private", choices=[]), "model_mismatch"),
    ],
)
async def test_interrupted_stream(replay, block, error):
    result = await replay((1, delta(content="partial")), (2, block))
    assert result.error == error and "private" not in repr(result)
    assert result.text == "partial" and result.metrics["elapsed_s"] == 2
    assert result.metrics["decode_tps"] is None


async def test_http_failure(replay):
    result = await replay((1, b"private"), status=403)
    assert result.error == "http_error" and result.metrics["http_status"] == 403
    assert "private" not in repr(result)


async def test_cancellation_propagates(replay):
    with pytest.raises(asyncio.CancelledError):
        await replay((1, asyncio.CancelledError()))


async def test_single_event_with_early_stop_and_missing_optional_usage(replay):
    result = await replay((0, delta("stop", {"completion_tokens": 1}, content="yes")), (1, DONE))
    assert result.error is None and result.finish == "stop"
    m = result.metrics
    assert m["visible_s"] == m["ttft_s"] == 0
    assert m["reasoning_s"] is m["max_gap_s"] is None
    assert m["reasoning_tokens"] is m["input_tokens"] is m["cached_tokens"] is None
    assert m["decode_tps"] is m["estimated_tps"] is None
    assert m["e2e_tps"] == 1


async def test_finish_is_allowlisted(replay):
    result = await replay((1, delta("private", content="ok") + DONE))
    assert result.finish == "other" and "private" not in repr(result)


async def test_top_level_reasoning_usage(replay):
    result = await replay(
        (1, delta(reasoning="why")),
        (2, delta("stop", content="ok")),
        (3, event(usage={"completion_tokens": 2, "reasoning_tokens": 1}) + DONE),
    )
    assert result.metrics["reasoning_tokens"] == 1
    assert result.metrics["output_tokens"] == 2
