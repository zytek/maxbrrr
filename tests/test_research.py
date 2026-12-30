import hashlib
import json
import time
from pathlib import Path

import pytest

from maxbrrr import config, replay, research
from maxbrrr.domain import Run

ROOT = Path(__file__).parents[1]


def test_mappings_and_recipe_drift():
    for name, label, mapped in (
        ("flash-low", "high", "xhigh"),
        ("flash-medium", "medium", "medium"),
        ("infernix-qwen4-low", "medium", "high"),
    ):
        _, p = config.load_profile(ROOT, name, None, None)
        assert research.read(ROOT, p).modes[label] == mapped
        with pytest.raises(ValueError):
            research.read(ROOT, p.model_copy(update={"build": "changed"}))
        p.sampling["top_k"] = 1
        with pytest.raises(ValueError):
            research.read(ROOT, p)


@pytest.mark.parametrize("level", ["low", "high", "xhigh"])
def test_crown_profile(level):
    _, profile = config.load_profile(ROOT, f"spark-cu-crown-{level}", None, None)
    review = research.read(ROOT, profile)
    assert profile.engine == "spark-cu"
    assert profile.reasoning == review.modes[level] == level


def test_snapshot_identity(tmp_path):
    _, p = config.load_profile(ROOT, "flash-low", None, None)
    review = research.read(ROOT, p)
    facts = {
        "url": p.url,
        "model": p.model,
        "engine": p.engine,
        "captured_at": time.time(),
        "launch_id": "lab01",
        "template_sha256": review.template_sha256,
        "thinking_budget": 12288,
        "adapter": "off",
        "recipe": {
            "host_cache_mib": 3072,
            "ngram_cache_mib": 1024,
            "slots": 4,
            "kv_capacity": 524288,
            "kv_format": "int8",
            "ngram_residency": "volume",
            "draft_revision": "mtp",
            "artifact_manifest": "c" * 64,
        },
    }
    facts.update({k: config.settings(p, False, 90)[k] for k in config.CRITICAL})

    def verify(suite=None, unified=False):
        raw = json.dumps(facts).encode()
        path = tmp_path / "snapshot.toml"
        path.write_text(f'source="facts.json"\nsource_sha256="{hashlib.sha256(raw).hexdigest()}"')
        (tmp_path / "facts.json").write_bytes(raw)
        observed = {"model": p.model}
        config.attest(path, p, observed)
        research.launch_evidence(path, p, review, observed, "low", suite=suite, unified=unified)
        return observed

    assert verify()["launch_id"] == "lab01"
    facts["recipe"]["dry_multiplier"] = 0.0
    facts["baseline_dry_multiplier"] = 0.8
    with pytest.raises(ValueError):
        verify()
    facts["dry_change_reason"] = "exact-copy-regression"
    assert verify()["recipe_dry_multiplier"] == 0.0
    assert verify()["baseline_dry_multiplier"] == 0.8
    with pytest.raises(ValueError):
        verify("tool-decisions")
    probe = verify("agent-probe", unified=True)
    assert probe["thinking_budget"] == 12288 and probe["previous_reasoning_limit"] == 1536
    facts["previous_thinking_budgets"] = {"single-repair-quick": 6144}
    assert verify("single-repair-quick", unified=True)["previous_reasoning_limit"] == 6144
    facts["thinking_budget"] = 1536
    assert verify("tool-decisions")["thinking_budget"] == 1536
    with pytest.raises(ValueError):
        verify("full")
    facts["thinking_budget"] = 12288
    before = verify()["recipe_digest"]
    facts["recipe"]["host_cache_mib"] = 1024
    assert verify()["recipe_digest"] != before
    facts["thinking_budget"] = 4096
    with pytest.raises(ValueError):
        verify()
    facts.update(
        thinking_budget=12288, adapter="demo", adapter_active=True, all_targets_loaded=True
    )
    review.adapter = "demo"
    review.adapter_sha256 = "b" * 64
    with pytest.raises(ValueError):
        verify()
    facts["adapter_sha256"] = review.adapter_sha256
    assert verify()["adapter_sha256"] == "b" * 64


async def test_probe_miss_is_retained(monkeypatch):
    _, p = config.load_profile(ROOT, "flash-low", None, None)

    async def probe(r, *args):
        for a in r.attempts:
            a.status = "pass"
        r.attempts[0].status = "fail"
        r.attempts[0].error = "invalid_response"

    monkeypatch.setattr(research.workloads, "probe", probe)
    evidence = {"model": p.model, "launch_id": "pilot"}
    await research.preflight(None, p, evidence)
    assert evidence["probe_passes"] == 5 and "invalid_response" in evidence["probe_results"]


async def test_replay_rejects_reduced_cap(tmp_path):
    from maxbrrr import history

    _, p = config.load_profile(ROOT, "flash-low", None, None)

    def run(ctx):
        return Run(
            engine=p.engine,
            model=p.model,
            profile="flash-low",
            protocol="full-v1",
            evaluator="new",
            attempts=[],
            settings={"timing": "pi-json-v1"},
            evidence={"context": ctx},
        )

    r = run(262144)
    await replay.prepare(tmp_path, r, None, None, p)
    history.finish(tmp_path, r)
    with pytest.raises(replay.ReplayError, match="limits"):
        await replay.prepare(tmp_path, run(8192), r.id, None, p)


def test_distinct_sweep_prefers_native_effort_including_xhigh():
    for name, levels in (
        ("flash-xhigh", ["off", "low", "medium", "xhigh"]),
        ("infernix-qwen4-xhigh", ["off", "low", "high", "xhigh"]),
    ):
        _, p = config.load_profile(ROOT, name, None, None)
        assert research.distinct_levels(research.read(ROOT, p).modes) == levels
    assert research.distinct_levels({"low": "low", "high": "max"}) == ["low", "high"]
    assert research.distinct_levels({"template": "unknown"}) == []


def test_default_sweep_dispatches_native_levels_once(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from maxbrrr import cli

    for folder in ("profiles", "research"):
        (tmp_path / folder).symlink_to(ROOT / folder)
    sent = []
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kw: sent.append(kw["level"]))
    for profile, levels in (
        ("flash-low", ["off", "low", "medium", "xhigh"]),
        ("infernix-qwen4-low", ["off", "low", "high", "xhigh"]),
    ):
        result = CliRunner().invoke(
            cli.app, ["--root", str(tmp_path), "sweep", "reasoning", "--profile", profile]
        )
        assert result.exit_code == 1 and sent == levels, result.output
        sent.clear()


async def test_probe_shapes_keep_values_private_and_do_not_change_scoring(monkeypatch):
    from maxbrrr import workloads
    from maxbrrr.stream import Response

    _, p = config.load_profile(ROOT, "flash-low", None, None)
    sent = []

    async def stream(http, url, payload, **kwargs):
        sent.append(payload)
        if len(sent) > 2:
            args = '{"content":"private-generated-value"}' if len(sent) == 3 else '{"extra":1}'
            name = "write_file"
        else:
            args = json.dumps({"path": f"src/{'ab'[len(sent) - 1]}.txt"})
            name = "read_file"
        return Response(
            finish="tool_calls",
            calls=[{"id": "id", "type": "function", "function": {"name": name, "arguments": args}}],
        )

    monkeypatch.setattr(workloads, "stream", stream)
    data = {"model": p.model, "launch_id": "unit"}
    async with config.client(1) as client:
        await research.preflight(client, p, data)
    assert data["probe_passes"] == 2 and len(sent) == 4
    assert data["probe_results"].count("missing_prerequisite") == 2
    assert data["probe_misses_v1"] == "edit-a wrong_value, edit-b arguments"
    assert "private-generated-value" not in str(data)
    assert workloads._probe_shape("edit-a", Response(finish="stop")) == "no_call"
    assert workloads._probe_shape("resume-a", Response(finish="length")) == "length"


def test_request_only_allowance_exclusive_to_study(tmp_path):
    _, p = config.load_profile(ROOT, "vllm-qwen4-high", None, None)
    review = research.read(ROOT, p)
    facts = {
        "launch_id": "lab01",
        "template_sha256": review.template_sha256,
        "recipe": {"slots": 4},
        "adapter": "off",
        "reasoning": "high",
        "thinking_budget_source": "request-only",
    }
    raw = json.dumps(facts).encode()
    (tmp_path / "facts.json").write_bytes(raw)
    path = tmp_path / "evidence.toml"
    path.write_text('source="facts.json"')
    observed = {
        "operator_source": hashlib.sha256(raw).hexdigest(),
        **{"operator_" + k: "attested" for k in config.CRITICAL},
    }
    for suite, unified in (("full", True), ("width-study", False)):
        with pytest.raises(ValueError):
            research.launch_evidence(
                path, p, review, observed, "high", suite=suite, unified=unified
            )
    research.launch_evidence(path, p, review, observed, "high", suite="width-study", unified=True)
    assert (
        "thinking_budget" not in observed and observed["thinking_budget_source"] == "request-only"
    )
    review.thinking_budget = 100
    with pytest.raises(ValueError):
        research.launch_evidence(
            path, p, review, observed, "high", suite="width-study", unified=True
        )
