"""Use an in-memory endpoint. No native launcher or engine installation is required."""

import hashlib
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from spark_eval import config, upstream
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run


def invoke(root, *args):
    return CliRunner().invoke(
        app, ["--root", str(root), "upstream", *map(str, args)], catch_exceptions=False
    )


def record(root):
    assert not (root / "results").exists()
    (path,) = (root / "upstream").glob("*.json")
    assert "private" not in path.read_text()
    return json.loads(path.read_text())


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    folder = tmp_path / "examples/cli/messages"
    folder.mkdir(parents=True)
    for name, (_, cap) in upstream.FIXTURES.items():
        data = json.dumps([{"role": "user", "content": "private " + name}]).encode()
        (folder / f"{name}.json").write_bytes(data)
        monkeypatch.setitem(upstream.FIXTURES, name, (hashlib.sha256(data).hexdigest(), cap))
    return tmp_path


@pytest.fixture
def peer(tmp_path, monkeypatch):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/ninfer-qwen4.toml").write_text(
        Path("profiles/ninfer-qwen4.toml").read_text()
    )
    seen = []

    def handler(req):
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen4-35b-a3b"}]})
        if req.url.path == "/monitor/info":
            return httpx.Response(
                200, json={"configuration": {"context_cache.prefix_reuse": False}}
            )
        assert req.url.path == "/v1/chat/completions"
        body = json.loads(req.content)
        seen.append(body)
        n = body["max_completion_tokens"]
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"finish_reason": "length", "message": {"content": "private"}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": n},
                "timings": {"predicted_n": n, "predicted_per_second": 123.5},
            },
        )

    monkeypatch.setattr(
        config, "client", lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(config, "machine", lambda: {"inventory_version": 1})
    return seen


def test_upstream_run(tmp_path, checkout, peer):
    result = invoke(tmp_path, "run", "--source", checkout)
    assert result.exit_code == 0 and "private" not in result.output
    assert [b["max_completion_tokens"] for b in peer] == [8, 8192]
    assert all(
        not b["stream"]
        and not b["enable_thinking"]
        and b["seed"] == 7632647173703958409
        and "temperature" not in b
        for b in peer
    )
    r = Run.model_validate(record(tmp_path))
    assert (
        r.settings["source_revision"] == upstream.NINFER and r.settings["kind"] == "adapted-subset"
    )
    assert r.warmup.status == r.attempts[0].status == "pass"
    assert r.duration_s == r.attempts[0].metrics["elapsed_s"]
    assert r.attempts[0].metrics["server_tps"] == 123.5
    assert r.machine["inventory_version"] == 1


def test_installed_frozen_payload(tmp_path, peer):
    checkout = Path("../ninfer")
    if not checkout.exists():
        pytest.skip("Optional pinned NInfer checkout absent")
    assert invoke(tmp_path, "run", "--source", checkout).exit_code == 0
    assert "160 synthetic placeholder" in peer[1]["messages"][0]["content"]


def test_reject_modified_workload(tmp_path, checkout, peer):
    (checkout / "examples/cli/messages/text_smoke_zh.json").write_text("[]")
    assert invoke(tmp_path, "run", "--source", checkout).exit_code == 2 and not peer


def test_failed_warmup_survives(tmp_path, checkout, monkeypatch, peer):
    def handler(req):
        if req.method == "POST":
            raise httpx.ReadTimeout("private")
        return httpx.Response(404)

    monkeypatch.setattr(
        config, "client", lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    assert invoke(tmp_path, "run", "--source", checkout).exit_code == 1
    r = Run.model_validate(record(tmp_path))
    assert (
        r.warmup.error == "timeout" and r.attempts[0].status == "pending" and r.duration_s is None
    )


def test_ninfer_native(tmp_path):
    path = tmp_path / "private.json"
    data = {
        "artifact_type": "ninfer_serve_concurrency_bench_point",
        "schema_version": 5,
        "suite": "decode-saturation",
        "model": "qwen4",
        "sampling_mode": "stochastic",
        "speculative_mode": "dflash2_7",
        "kv_dtype": "fp8",
        "proposal_head": "optimized",
        "concurrency": 1,
        "request_count": 1,
        "server_log": "/private/log",
        "command": ["private"],
        "totals": {"prompt_tokens": 150, "completion_tokens": 8192},
        "requests": [
            {
                "fixture": "scenario_structured_jsonl",
                "seed": 1,
                "requested_output_tokens": 8192,
                "prompt_tokens": 150,
                "completion_tokens": 8192,
                "elapsed_seconds": 42,
                "finish_reason": "length",
            }
        ],
        "metrics": {
            "wave_makespan_seconds": 42,
            "steady": {"intervals": 38, "seconds": 38, "decode_tokens_per_second": 220},
        },
    }
    path.write_text(json.dumps(data))
    args = ["import", "ninfer", path]
    assert invoke(tmp_path, *args).exit_code == 2
    args.extend(["--revision", upstream.NINFER])
    assert invoke(tmp_path, *args).exit_code == 0
    summary = record(tmp_path)
    assert summary["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert summary["metrics"]["steady_decode_tps"] == 220
    data["totals"]["completion_tokens"] = 42
    path.write_text(json.dumps(data))
    assert invoke(tmp_path, *args).exit_code == 2


def test_hibana_native(tmp_path):
    path = tmp_path / "scorecard.json"
    data = {
        "manifest": {
            "source": upstream.HIBANA,
            "engine": upstream.HIBANA,
            "dirty": False,
            "workload_sha256": upstream.LOSSY,
            "baseline": {"profile": "exact"},
            "candidate": {"profile": "fast"},
            "target": "qwen4",
            "arms": {"baseline": {"settings": {"path": "/private"}}, "candidate": {}},
        },
        "layer1": {"all": {"argmax": 0.97, "kl": 0.01}},
        "layer2": {"decode_tps": {"ratio": 1.5, "ci95": [1.1, 1.9], "n": 28}},
        "layer3": {
            "tasks": {"gsm8k": {}},
            "pooled": {"n": 95, "wins": 1, "losses": 6, "delta": -5.3, "p": 0.15},
        },
        "stage": "screen",
        "verdict": "rejected",
        "why": ["private"],
    }
    path.write_text(json.dumps(data))
    assert invoke(tmp_path, "import", "hibana", path).exit_code == 0
    summary = record(tmp_path)
    assert summary["upstream_verdict"] == "rejected"
    assert summary["metrics"]["losses"] == 6 and summary["metrics"]["low95"] == 1.1
    for key, value in (("p", 1.01), ("n", 2), ("wins", 99), ("delta", 120)):
        pooled = data["layer3"]["pooled"]
        old = pooled[key]
        pooled[key] = value
        with pytest.raises(ValueError):
            upstream._hibana(data)
        pooled[key] = old
    data["manifest"]["dirty"] = True
    path.write_text(json.dumps(data))
    assert invoke(tmp_path, "import", "hibana", path).exit_code == 2


@pytest.mark.parametrize(
    "key", ["reasoning", "reasoning_content", "completion_tokens_details", "reasoning_tokens"]
)
def test_hidden_reasoning(key):
    a = Attempt(case="scenario_structured_jsonl", cap=8192)
    message = {"content": "visible"}
    usage = {"prompt_tokens": 120, "completion_tokens": 8192}
    if key == "completion_tokens_details":
        usage[key] = {"reasoning_tokens": 8}
    elif key == "reasoning_tokens":
        usage[key] = 8
    else:
        message[key] = "private"
    upstream._check(
        {"usage": usage, "choices": [{"finish_reason": "length", "message": message}]}, "m", a
    )
    assert a.status == "fail" and "reasoning_mismatch" in a.flags


def test_provider_sampling_conflicts(tmp_path, checkout, peer, monkeypatch):
    async def discover(*args):
        return {
            "runtime_generation_sampling_top_k": 10,
            "runtime_generation_sampling_temperature": 0.6000000238,
            "runtime_generation_sampling_top_p": "model",
        }

    monkeypatch.setattr(config, "discover", discover)
    assert invoke(tmp_path, "run", "--source", checkout).exit_code == 1
    r = Run.model_validate(record(tmp_path))
    assert r.conflicts == ["sampling_top_k"]
    assert r.settings["sampling"] == "provider-default" and r.settings["target_top_k"] == 20
    assert "top_k" not in peer[1]


def test_reconcile_cache_fields():
    a = Attempt(case="warmup", cap=8)
    data = {
        "usage": {
            "prompt_tokens": 120,
            "completion_tokens": 8,
            "prompt_tokens_details": {"cached_tokens": 80},
        },
        "choices": [{"finish_reason": "length", "message": {"content": "visible"}}],
    }
    upstream._check(data, "m", a)
    assert a.metrics["cached_tokens"] == 80 and "observed_reuse" in a.flags
    data["timings"] = {"cache_n": 0}
    b = Attempt(case="warmup", cap=8)
    with pytest.raises(ValueError):
        upstream._check(data, "m", b)
    assert "observed_reuse" in b.flags and "cached_tokens" not in b.metrics


def benchy_data():
    sample = {"mean": 3, "std": 1, "values": [2, 4], "note": "private"}
    return {
        "model": "private",
        "latency_mode": "api",
        "latency_ms": 1.5,
        "prefix_caching_enabled": True,
        "max_concurrency": 4,
        "benchmarks": [
            {
                "concurrency": 4,
                "context_size": 8192,
                "prompt_size": 512,
                "response_size": 128,
                "is_context_prefill_phase": phase,
                "pp_throughput": sample,
                "tg_throughput": None if phase else sample,
                "tg_req_throughput": None if phase else sample,
                "e2e_ttft": sample,
            }
            for phase in (True, False)
        ],
    }


def test_benchy_isolated_and_redacted(tmp_path):
    path = tmp_path / "private.json"
    path.write_text(json.dumps(benchy_data()))
    assert invoke(tmp_path, "import", "llama-benchy", path).exit_code == 2
    assert (
        invoke(tmp_path, "import", "llama-benchy", path, "--revision", upstream.BENCHY).exit_code
        == 0
    )
    data = record(tmp_path)
    assert data["source_revision"] == upstream.BENCHY
    load, turn = data["rows"]
    assert load["is_context_prefill_phase"] and load["metrics"]["tg_throughput"] is None
    assert turn["metrics"]["e2e_ttft"] == {"mean": 3, "std": 1, "n": 2}


@pytest.mark.parametrize("bad", [True, -3, float("nan"), 2, "private"])
def test_benchy_invalid_metric(tmp_path, bad):
    d = benchy_data()
    d["benchmarks"][0]["e2e_ttft"]["mean"] = bad
    path = tmp_path / "input.json"
    path.write_text(json.dumps(d))
    assert (
        invoke(tmp_path, "import", "llama-benchy", path, "--revision", upstream.BENCHY).exit_code
        == 2
    )
    assert not (tmp_path / "upstream").exists()
