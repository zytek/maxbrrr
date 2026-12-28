"""Public catalog and paid inference are both simulated."""

import hashlib
import json
import shutil
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from maxbrrr import archive, config, history, openrouter, pi
from maxbrrr.cli import app
from maxbrrr.domain import Run

NAME = "openrouter-qwen4-bf16"
MODEL = "qwen/qwen4-35b-a3b"
CANONICAL = MODEL + "-20261203"
SECRET = "sk-private-synthetic"
PRIVATE = "private content"


@pytest.fixture
def peer(tmp_path, monkeypatch):
    (tmp_path / "profiles").mkdir()
    shutil.copy(Path("profiles") / (NAME + ".toml"), tmp_path / "profiles")
    monkeypatch.setenv("MAXBRRR_API_KEY", "wrong-local-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", SECRET)
    endpoint = {
        "model_id": MODEL,
        "tag": "featherless/bf16",
        "provider_name": "Featherless",
        "context_length": 1048576,
        "quantization": "bf16",
    }
    posts = []
    response = {"model": CANONICAL, "provider": "Featherless", "usage": {"cost": 0.00052}}

    def handle(req):
        assert str(req.url).startswith(openrouter.BASE + "/")
        if req.method == "GET":
            assert "authorization" not in req.headers
            if req.url.path == "/api/v1/models":
                return httpx.Response(
                    200, json={"data": [{"id": MODEL, "canonical_slug": CANONICAL}]}
                )
            assert req.url.path == f"/api/v1/models/{MODEL}/endpoints"
            return httpx.Response(200, json={"data": {"id": MODEL, "endpoints": [endpoint]}})
        assert req.headers["authorization"] == "Bearer " + SECRET
        assert req.url.path == "/api/v1/chat/completions"
        posts.append(req.content)
        event = {
            **response,
            "id": PRIVATE,
            "choices": [{"delta": {"content": PRIVATE}, "finish_reason": "stop"}],
        }
        return httpx.Response(
            200, content=f": OPENROUTER PROCESSING\n\ndata: {json.dumps(event)}\n\ndata: [DONE]\n\n"
        )

    monkeypatch.setattr(config, "transport", lambda: httpx.MockTransport(handle))
    return endpoint, posts, response


def invoke(root, *args):
    result = CliRunner().invoke(
        app, ["--root", str(root), *args, "-p", NAME], catch_exceptions=False
    )
    assert all(v not in result.output for v in (SECRET, PRIVATE, "wrong-local-key"))
    return result


def test_catalog_no_generation_or_credential(tmp_path, peer, monkeypatch):
    endpoint, posts, _ = peer
    monkeypatch.delenv("OPENROUTER_API_KEY")
    result = invoke(tmp_path, "inspect")
    assert result.exit_code == 0
    assert json.loads(result.output)["observed"]["catalog_quantization"] == "bf16"
    assert "OPENROUTER_API_KEY" in invoke(tmp_path, "run", "speed").output
    endpoint["quantization"] = "fp8"
    assert invoke(tmp_path, "inspect").exit_code == 2
    assert not posts and not (tmp_path / "results").exists()


@pytest.mark.parametrize(
    "args",
    [
        ("run", "task", "private-a"),
        ("run", "task", "pack-a"),
        ("run", "speed", "--telemetry"),
        ("run", "stability"),
    ],
)
def test_no_local_extras_or_private_captures(tmp_path, peer, args):
    assert invoke(tmp_path, *args).exit_code == 2
    assert not peer[1]


def test_route_and_claims(tmp_path, peer):
    _, posts, _ = peer
    # Tool rows fail on purpose. The initial result and both failed attempts must survive.
    assert invoke(tmp_path, "run", "speed").exit_code == 1
    assert len(posts) == 11
    for raw in posts:
        body = json.loads(raw)
        assert body["provider"] == {
            "only": ["featherless/bf16"],
            "quantizations": ["bf16"],
            "require_parameters": True,
            "allow_fallbacks": False,
            "data_collection": "deny",
        }
        assert body["reasoning"] == {"effort": "none"}
        assert not {"chat_template_kwargs", "reasoning_effort", "stream_options"} & body.keys()
    (path,) = (tmp_path / "results").glob("*.json")
    r = history.read(tmp_path, path.stem)
    assert r.settings["wire_effort"] == "none"
    assert r.settings["remote_model"] == MODEL and r.evidence["verified_precision"] is None
    assert r.warmup.request_hash == hashlib.sha256(posts[0]).hexdigest()
    assert r.warmup.metrics["openrouter_cost_credits"] == 0.00052
    assert r.warmup.metrics["openrouter_provider_matches"] == 1
    assert r.warmup.metrics["decode_tps"] is None
    assert r.attempts[-1].status == "fail"
    assert "hosted reference" in history.eligibility(r)
    local = r.model_copy(update={"engine": "vllm"})
    assert history.timing_exclusions(local, r, history.matched(local, r))["short.1"] == [
        "hosted_reference"
    ]
    assert archive.validate(tmp_path)["results"] == 1
    for text in [path.read_text(), history.report(r)]:
        assert all(v not in text for v in (SECRET, PRIVATE, "wrong-local-key"))
    assert invoke(tmp_path, "replay", r.id).exit_code == 1
    assert len(posts) == 22
    assert archive.validate(tmp_path)["results"] == 2


@pytest.mark.parametrize("key", ["provider", "model"])
def test_failed_identity_not_echoed(tmp_path, peer, key):
    peer[2][key] = PRIVATE
    assert invoke(tmp_path, "run", "speed").exit_code == 1
    (path,) = (tmp_path / "results").glob("*.json")
    assert PRIVATE not in path.read_text()
    assert Run.model_validate_json(path.read_bytes()).warmup.error == key + "_mismatch"
    assert len(peer[1]) == 1


async def test_pi_receipts_and_missing_evidence(tmp_path, peer):
    _, p = config.load_profile(tmp_path, NAME, None, None)
    assert p.api_key() == SECRET
    assert config.Profile(url="http://localhost/v1", model="model").api_key() == "wrong-local-key"
    with pytest.raises(ValueError):
        config.Profile.model_validate({**p.model_dump(), "url": "https://other.invalid"})
    route = p.openrouter
    data = route.payload(
        {
            "model": MODEL,
            "max_tokens": 20,
            "reasoning_effort": "high",
            "chat_template_kwargs": {"enable_thinking": True},
        }
    )
    assert data["reasoning"] == {"effort": "high"}

    async def events(provider):
        yield (
            b'data: {"model":"'
            + CANONICAL.encode()
            + b'","provider":"'
            + provider
            + b'","choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"cost":0.1}}\n\ndata: [DONE]\n\n'
        )

    receipt = openrouter.Receipt(route)
    assert await pi._validate_response(events(b"Featherless"), data, None, receipt=receipt) is None
    assert receipt.model_seen and receipt.provider_seen and receipt.cost == 0.1
    assert (
        await pi._validate_response(events(b"wrong"), data, None, receipt=openrouter.Receipt(route))
        == "pi_provider_mismatch"
    )
    mixed = openrouter.accounting([receipt, openrouter.Receipt(route)])
    assert mixed["openrouter_cost_credits"] is None
    assert mixed["openrouter_cost_reports"] == 1 and mixed["openrouter_requests"] == 2


async def test_pi_bridge_injects_route_outside_child(tmp_path, peer, monkeypatch):
    import asyncio
    import socket

    _, profile = config.load_profile(tmp_path, NAME, None, None)
    _, posts, _ = peer
    fixed = {
        "model": MODEL,
        "max_tokens": 20,
        "stream": True,
        "reasoning_effort": "high",
        "chat_template_kwargs": {"enable_thinking": True},
    }
    coverage = pi._Coverage(route=profile.openrouter)
    raw = json.dumps(
        {
            "model": "controlled",
            "stream": True,
            "reasoning_effort": "high",
            "messages": [{"role": "user", "content": "test"}],
            "provider": {"only": ["other"]},
        }
    ).encode()
    async with config.profile_client(1, profile) as client:
        client.headers["Authorization"] = "Bearer " + profile.api_key()
        with socket.socket(socket.AF_UNIX) as listener:
            # Use a short socket name even under macOS temporary roots.
            from tempfile import TemporaryDirectory

            with TemporaryDirectory(dir="/tmp") as work:
                name = work + "/bridge"
                listener.bind(name)
                listener.listen(1)
                listener.setblocking(False)
                bridge = asyncio.create_task(
                    pi._bridge(listener, client, profile.url, fixed, coverage)
                )
                try:
                    reader, writer = await asyncio.open_unix_connection(name)
                    writer.write(len(raw).to_bytes(4, "big") + raw)
                    output = await asyncio.wait_for(reader.read(), 2)
                    writer.close()
                    await writer.wait_closed()
                finally:
                    bridge.cancel()
                    await asyncio.gather(bridge, return_exceptions=True)
    assert b"200 OK" in output and SECRET.encode() not in output
    assert json.loads(posts[0])["provider"]["only"] == ["featherless/bf16"]
    assert coverage.validated == 1 and coverage.receipts[0].cost == 0.00052


def test_receipt_only_trailer_has_no_payload_time():
    from maxbrrr.stream import _Stream

    _, p = config.load_profile(Path("."), NAME, None, None)
    finish = {"choices": [{"index": 0, "delta": {"content": "ok"}, "finish_reason": "stop"}]}
    trailer = {
        "choices": [
            {"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14, "cost": 0.0001},
    }
    receipt = openrouter.Receipt(p.openrouter)
    state = _Stream(receipt)
    state.event(finish, 1, MODEL)
    state.event(trailer, 2, MODEL)
    assert state.times == [1] and state.result.text == "ok"
    assert state.counts["output_tokens"] == 2 and receipt.cost == 0.0001
    with pytest.raises(ValueError):
        state.event(trailer, 3, MODEL)
    for event in (
        trailer,
        {**trailer, "usage": None},
        {**trailer, "choices": finish["choices"]},
        {**trailer, "choices": [{"delta": {}, "finish_reason": "length"}]},
        {**trailer, "choices": [{"delta": {"reasoning": "late"}, "finish_reason": "stop"}]},
    ):
        state = _Stream(None if event is trailer else openrouter.Receipt(p.openrouter))
        state.event(finish, 1, MODEL)
        with pytest.raises(ValueError):
            state.event(event, 2, MODEL)
