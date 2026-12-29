"""Private replay uses the ordinary streaming parser over simulated HTTP only."""

import asyncio
import json
from hashlib import sha256

import httpx
import pytest

from maxbrrr import peer_probe

BASE = "http://127.0.0.1:8123/v1"
TARGET = {
    "model": "private-model",
    "messages": [{"role": "user", "content": "private-target"}],
    "seed": 1,
    "temperature": 0.3,
    "stream_options": {"include_usage": False, "continuous_usage_stats": True},
}
PEER = {"model": "private-model", "messages": [{"role": "user", "content": "private-peer"}]}


def _event(**fields):
    return f"data: {json.dumps(fields)}\n\n".encode()


def _response(identifier="private-id", path="α"):
    def delta(finish=None, **fields):
        return _event(choices=[{"delta": fields, "finish_reason": finish}])

    return httpx.Response(
        200,
        content=(
            delta(role="assistant")
            + delta(reasoning_content="private-thought")
            + delta(content="private-content")
            + delta(
                tool_calls=[
                    {
                        "id": identifier,
                        "type": "function",
                        "function": {"name": "private-tool", "arguments": '{"path":"'},
                    }
                ]
            )
            + delta("tool_calls", tool_calls=[{"function": {"arguments": path + '"}'}}])
            + _event(
                choices=[],
                usage={
                    "prompt_tokens": 25,
                    "completion_tokens": 10,
                    "prompt_tokens_details": {"cached_tokens": 7},
                    "completion_tokens_details": {"reasoning_tokens": 4},
                },
            )
            + b"data: [DONE]\n\n"
        ),
    )


@pytest.fixture
def serve(monkeypatch):
    def install(handler):
        monkeypatch.setattr(
            peer_probe.config,
            "transport",
            lambda: httpx.MockTransport(handler),
        )

    install(lambda req: pytest.fail("unexpected request"))
    return install


async def test_all_orders_overlap_and_private_evidence(serve):
    order = []
    calls = []
    # The leader cannot finish until the delayed partner has arrived.
    ready = asyncio.Event()

    async def handler(request):
        assert request.method == "POST" and request.url == BASE + "/chat/completions"
        body = json.loads(request.content)
        assert body["stream"] is True and body["seed"] == 42
        assert body["stream_options"]["include_usage"] is True
        name = body["messages"][0]["content"].removeprefix("private-")
        order.append(name)
        n = len(order)
        if name == "target":
            assert body["temperature"] == 0.3 and body["stream_options"]["continuous_usage_stats"]
            calls.append(sha256(request.content).hexdigest())
        if n in (2, 7):
            ready.clear()
            await asyncio.wait_for(ready.wait(), timeout=1)
        elif n in (3, 8):
            ready.set()
        return _response(f"private-id-{n}", "αβ" if n == 8 else "α")

    serve(handler)
    rows = [
        row
        async for row in peer_probe.probe(
            BASE, TARGET, seed=42, peer=PEER, mode="all", repeats=2, delay_s=0.001
        )
    ]
    assert "private-" not in json.dumps(rows)
    assert order[:5] == ["target", "target", "peer", "peer", "target"]
    assert order[5:] == ["target", "peer", "target", "peer", "target"]
    assert [r["mode"] for r in rows] == ["solo", "paired", "serial"] * 2
    assert [r["repeat"] for r in rows] == [1, 1, 1, 2, 2, 2]
    assert TARGET["seed"] == 1 and not TARGET["stream_options"]["include_usage"]
    assert set(calls) == {rows[0]["target"]["request_sha256"]}
    for row in rows:
        t, p = row["target"], row["peer"]
        assert t["error"] is None and t["finish"] == "tool_calls" and t["tool_count"] == 1
        assert t["input_tokens"] == 25 and t["output_tokens"] == 10
        assert t["cached_tokens"] == 7 and t["reasoning_tokens"] == 4
        assert 0 <= t["ttft_s"] <= t["duration_s"]
        if row["mode"] == "solo":
            assert p is None and row["overlap_s"] is None
        elif row["mode"] == "serial":
            assert row["overlap_s"] == 0 and p["duration_s"] <= t["start_s"]
        else:
            assert row["lead"] == ("target" if row["repeat"] == 1 else "peer")
            assert row[row["lead"]]["start_s"] == 0
            assert row["overlap_s"] == pytest.approx(
                row["peer" if row["repeat"] == 1 else "target"]["duration_s"]
            )
            assert row["overlap_s"] > 0
    a, b, changed = rows[0]["target"], rows[1]["target"], rows[4]["target"]
    assert a["sha256"] == b["sha256"] != changed["sha256"]
    assert a["ids_sha256"] != b["ids_sha256"]
    assert a["tools_sha256"] == b["tools_sha256"] != changed["tools_sha256"]
    assert a["reasoning_sha256"] == changed["reasoning_sha256"]
    assert a["content_sha256"] == changed["content_sha256"]
    assert rows[1]["matches_first_solo"] and rows[1]["first_difference"] is None
    assert not rows[4]["matches_first_solo"]
    assert rows[4]["first_difference"] == {"field": "tools[0].arguments", "offset": 10}


async def test_paired_can_miss_overlap_and_does_not_invent_baseline(serve):
    serve(lambda req: _response())
    [row] = [
        row
        async for row in peer_probe.probe(
            BASE, TARGET, seed=0, peer=PEER, mode="paired", repeats=1, delay_s=0.01
        )
    ]
    assert row["matches_first_solo"] is None and row["overlap_s"] == 0
    assert row["peer"]["start_s"] >= 0.009


async def test_failed_control_and_timeout(serve):
    count = 0

    async def handler(request):
        nonlocal count
        count += 1
        if count == 1:
            await asyncio.Event().wait()
        return _response()

    serve(handler)
    rows = [row async for row in peer_probe.probe(BASE, TARGET, seed=9, repeats=3, timeout_s=0.02)]
    assert rows[0]["target"]["error"] == "timeout"
    assert rows[0]["target"]["sha256"] is None
    assert rows[1]["target"]["error"] is None
    assert all(r["matches_first_solo"] is None for r in rows)


def test_cli_preserves_errors_and_redacts(tmp_path, capsys, serve):
    responses = iter(
        [
            _response(),
            httpx.Response(307, headers={"location": "https://private-url.test/"}),
            httpx.Response(200, content=_event(error="private-error")),
            httpx.Response(
                200,
                content=_event(
                    choices=[
                        {"delta": {"reasoning": "private-other"}, "finish_reason": "private-finish"}
                    ]
                )
                + b"data: [DONE]\n\n",
            ),
        ]
    )
    serve(lambda req: next(responses))
    path = tmp_path / "private-file"
    path.write_text(json.dumps(TARGET))
    assert peer_probe.main(["--target", str(path), "--url", BASE, "--seed", "0"]) == 1
    out, err = capsys.readouterr()
    assert "private-" not in out + err
    rows = [json.loads(line) for line in out.splitlines()]
    assert [r["target"]["error"] for r in rows] == [None, "http_error", "server_error", None]
    assert rows[1]["target"]["http_status"] == 307
    assert rows[3]["target"]["finish"] == "other" and rows[3]["target"]["input_tokens"] is None
    assert rows[3]["first_difference"] == {"field": "reasoning", "offset": 8}


def test_cli_serial_retains_failed_peer_and_still_runs_target(tmp_path, capsys, serve):
    def handler(request):
        body = json.loads(request.content)
        if body["messages"] == PEER["messages"]:
            raise httpx.ReadError("private-error")
        return _response()

    serve(handler)
    target, peer = tmp_path / "private-target", tmp_path / "private-peer"
    target.write_text(json.dumps(TARGET))
    peer.write_text(json.dumps(PEER))
    args = ["--url", BASE, "--target", str(target), "--peer", str(peer), "--seed", "1"]
    assert peer_probe.main([*args, "--mode", "serial", "--repeats", "1"]) == 1
    out, err = capsys.readouterr()
    assert "private-" not in out + err
    row = json.loads(out)
    assert row["peer"]["error"] == "disconnect" and row["target"]["error"] is None
    assert row["lead"] == "peer" and row["overlap_s"] == 0
    with pytest.raises(SystemExit):
        peer_probe.main([*args, "--mode", "private-unknown"])
    assert "private-" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/v1",
        "http://8.8.8.8/v1",
        "http://127.0.0.1.example.org/v1",
        "http://private-token@127.0.0.1/v1",
        BASE + "?private-token",
        BASE + "#private-token",
        "file:///v1",
        "http://127.0.0.1/admin",
    ],
)
def test_cli_rejects_nonlocal_or_credentialed_url(url, serve, tmp_path, capsys):
    path = tmp_path / "private-path"
    path.write_text(json.dumps(TARGET))
    with pytest.raises(SystemExit) as exc:
        peer_probe.main(["--url", url, "--target", str(path), "--seed", "42"])
    assert exc.value.code == 2
    assert "private-" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "options",
    [
        {"mode": "paired"},
        {"peer": PEER},
        {"mode": "all", "peer": {}},
        {"repeats": 0},
        {"delay_s": float("nan")},
        {"timeout_s": -1},
    ],
)
async def test_invalid_settings_before_dispatch(options, serve):
    with pytest.raises(ValueError):
        await anext(peer_probe.probe(BASE, TARGET, seed=0, **options))


def test_no_ambient_key(monkeypatch):
    monkeypatch.setenv("MAXBRRR_API_KEY", "simulated-credential")
    with pytest.raises(ValueError, match="credential-free"):
        peer_probe._endpoint(BASE)
