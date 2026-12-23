import hashlib
import json
import time

import httpx
import pytest

from spark_eval import config, history, tasks, workloads
from spark_eval.domain import Attempt, Run, digest
from spark_eval.stream import Response


def candidate():
    cases = workloads.speed_plan()
    for a in cases:
        a.status = "pass"
        a.checks = {"thinking_off": True, "valid_call" if a.case == "tool" else "text": True}
        a.request_hash = digest(a.key)
        a.fixture = digest(workloads.speed_request(a, "<fresh>"))
        a.finish = "stop"
        a.metrics = {
            "input_tokens": a.target,
            "output_tokens": a.cap,
            "elapsed_s": 5.0,
            "decode_tps": 100.0,
            "e2e_tps": 90.0,
            "ttft_s": 0.25,
            "tool_s": 0.35,
            "visible_s": 0.3,
        }
    return Run(
        profile="test",
        engine="generic",
        model="model",
        evaluator="test",
        protocol="speed-v1",
        settings={"concurrency": 1, "timeout_s": 60},
        evidence={
            **dict.fromkeys(config.CRITICAL, "known"),
            "model": "model",
            "reasoning": "off",
            "sampling": "greedy",
            "operator_source": "test",
        },
        warmup=Attempt(case="warmup", status="pass"),
        attempts=cases,
        ended="2026-01-01",
        duration_s=50.0,
    )


def test_matrix_and_marker_scope():
    plan = workloads.speed_plan()
    assert len(plan) == 10
    assert sum(a.cap for a in plan) == 4608
    first = workloads.speed_request(plan[5], "v1")["messages"][0]["content"]
    second = workloads.speed_request(plan[6], "v1")["messages"][0]["content"]
    assert first != second and first[:50000] == second[:50000]
    assert not workloads.speed_request(plan[5], "v2")["messages"][0]["content"].startswith(
        first[:10]
    )


async def test_discovery_only_exports_safe_settings():
    p = config.Profile(url="http://test/v1", model="auto", engine="ninfer", context=262144)

    def server(req):
        if req.url.path == "/v1/models":
            return httpx.Response(
                200, json={"data": [{"id": "alias", "max_model_len": 131072, "secret": "omit"}]}
            )
        assert req.url.path == "/monitor/info"
        return httpx.Response(200, json={"version": "abc", "path": "/home/secret"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
        obs = await config.discover(client, p)
        assert p.model == "alias"
        assert obs == {
            "model": "alias",
            "context": 131072,
            "runtime_version": "abc",
            "runtime_info": True,
        }
        assert config.conflicts(p, config.settings(p, True, 60), obs) == ["context"]
        p.model = "other"
        with pytest.raises(ValueError, match="model mismatch"):
            await config.discover(client, p)


def test_runtime_snapshot(tmp_path):
    p = config.Profile(url="http://test/v1", model="alias")
    path = tmp_path / "proof.toml"
    log = tmp_path / "local.log"
    log.write_text(
        json.dumps(
            {
                "captured_at": time.time(),
                "model": "alias",
                "engine": "generic",
                "url": p.url,
                "weights": "rev",
                "private": "secret",
            }
        )
    )
    path.write_text(
        f'model="alias"\nengine="generic"\nsource="local.log"\nsource_sha256="{hashlib.sha256(log.read_bytes()).hexdigest()}"\nweights="rev"\n'
    )
    obs = {"model": "alias"}
    config.attest(path, p, obs)
    assert obs["weights"] == "rev" and "private" not in str(obs)
    log.write_text("different")
    with pytest.raises(ValueError, match="changed"):
        config.attest(path, p, obs)


def test_immutable_records_and_baseline(tmp_path):
    a = candidate()
    history.checkpoint(tmp_path, a)
    history.finish(tmp_path, a)
    assert history.read(tmp_path, a.id) == a
    assert not list((tmp_path / ".local/running").iterdir())
    assert history.reference(tmp_path, a, False) is None
    assert history.promote(tmp_path, a, False) is None
    assert history.reference(tmp_path, a, True) is None
    b = candidate()
    history.finish(tmp_path, b)
    assert history.promote(tmp_path, b, False) == a.id
    assert history.reference(tmp_path, b, False) == b
    with pytest.raises(FileExistsError):
        history.finish(tmp_path, a)
    (tmp_path / "results" / (b.id + ".json")).write_text(
        b.model_copy(update={"evaluator": "changed"}).model_dump_json()
    )
    with pytest.raises(ValueError, match="modified"):
        history.reference(tmp_path, b, False)
    with pytest.raises(ValueError):
        history.read(tmp_path, "../../etc")


def test_promotion_gates():
    a = candidate()
    assert not history.eligibility(a)
    for mutation in [
        lambda r: r.evidence.pop("weights"),
        lambda r: r.conflicts.append("model"),
        lambda r: r.attempts.pop(),
        lambda r: r.attempts[0].checks.update(ok=False),
        lambda r: r.attempts[0].metrics.pop("ttft_s"),
        lambda r: r.attempts[-1].metrics.pop("tool_s"),
        lambda r: r.attempts[0].flags.append("off_target"),
    ]:
        b = a.model_copy(deep=True)
        mutation(b)
        assert history.eligibility(b)


def test_compare_excludes_mismatches_and_buffered_decode():
    a, b = candidate(), candidate()
    b.attempts[0].metrics.update(decode_tps=90, ttft_s=0.30)
    b.attempts[1].status = "fail"
    b.attempts[2].metrics.update(decode_tps=None, estimated_tps=51100)
    b.attempts[3].finish = "length"
    b.attempts[4].fixture = "x"
    report = history.compare(a, b)
    assert "-10.0% candidate" in report and "+20.0% warning" in report
    assert "new failure" in report and "51100" not in report
    assert "Matched 9" in report
    assert "| edit.1 | pass → pass | decode_tps | 100 | 100 | — |" in report
    b.protocol = "other"
    assert not history.matched(a, b)


def test_interrupted(tmp_path):
    a = candidate()
    a.interrupted = True
    a.attempts[3].status = "running"
    history.finish(tmp_path, a)
    assert history.read(tmp_path, a.id).attempts[3].status == "interrupted"
    assert history.eligibility(a)


def test_workspace_transfer(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    (src / "ok").write_text("before")
    (work / "ok").write_text("after")
    assert tasks.collect(src, work, ["ok"]) == ({"ok": "after"}, True)
    (work / "bad").symlink_to("/etc/hosts")
    assert tasks.collect(src, work, ["ok", "bad"]) == ({"ok": "after"}, False)


def test_thinking_in_speed_rejected():
    a = workloads.speed_plan()[0]
    workloads.score_speed(a, Response(text="yes", reasoning="thinking", finish="stop"))
    assert a.status == "fail"


def test_incompatible_rows_are_never_promoted(tmp_path):
    a, b = candidate(), candidate()
    b.attempts = [b.attempts[0]] * 10
    assert history.eligibility(b)
    b = candidate()
    history.finish(tmp_path, a)
    history.promote(tmp_path, a, False)
    b.attempts[0].metrics.update(output_tokens=1, elapsed_s=0.1)
    assert history.eligibility(b)
    comparison = history.compare(a, b)
    assert "-98.0%" not in comparison and "output_tokens_changed" in comparison
    b.attempts[0].metrics["output_tokens"] = 128
    history.finish(tmp_path, b)
    with pytest.raises(ValueError):
        history.promote(tmp_path, b, False)


def test_discovery_contradicts_commit(tmp_path):
    p = config.Profile(url="http://test/v1", model="alias")
    log = tmp_path / "proof.json"
    log.write_text(
        json.dumps(
            {
                "captured_at": time.time(),
                "model": "alias",
                "engine": "generic",
                "url": p.url,
                "build": "A",
                "commit": "A",
            }
        )
    )
    wrapper = tmp_path / "proof.toml"
    wrapper.write_text(
        f'source="proof.json"\nsource_sha256="{hashlib.sha256(log.read_bytes()).hexdigest()}"'
    )
    with pytest.raises(ValueError, match="conflicting"):
        config.attest(wrapper, p, {"model": "alias", "runtime_commit": "B"})


def test_equal_pass_rates_hide_regressions():
    a, b = candidate(), candidate()
    for r in (a, b):
        r.protocol = "full-v1"
        r.settings["timing"] = "pi-json-v1"
    a.attempts[2].status = "fail"
    b.attempts[0].status = "fail"
    text = history.compare(a, b)
    assert "gained 1 · lost 1" in text
    b.attempts[1].status = "fail"
    text = history.compare(a, b)
    assert "intermittent failure" in text and "reproduced regression" not in text
    a.conflicts.append("weights")
    assert "Insufficient evidence" in history.compare(a, b)


def test_stability_needs_overlap():
    a, b = candidate(), candidate()
    for r in (a, b):
        r.protocol = "stability-v1"
    text = history.compare(a, b)
    assert "unconfirmed_overlap" in text
    assert "Paired successful wall-time" not in text
    b.settings["budget_s"] = 30
    assert not history.matched(a, b)


def test_frozen_plan():
    from pathlib import Path

    root = Path(__file__).parents[1]
    core = tasks.select(root, "full", None, None)
    assert len({a.fixture for a in core}) == 16
    assert len(tasks.select(root, "confirmation", None, None)) == 34
    assert len(tasks.select(root, "agent", None, None)) == 3


def test_duplicate_args_and_partial_cache():
    reply = Response(
        calls=[
            {
                "id": "a",
                "type": "function",
                "function": {"name": "read_file", "arguments": '{"path":"bad","path":"ok"}'},
            }
        ]
    )
    assert not workloads.exact_call(reply, "read_file", {"path": "ok"})
    a, b = candidate().attempts[6], candidate().attempts[6]
    for row, hits in [(a, 16), (b, 32000)]:
        row.metrics["cached_tokens"] = hits
        workloads.score_speed(row, Response(text="ok", finish="stop"))
    assert "partial_reuse" in a.flags
    assert "reuse_fraction_changed" in history.pair_issues(a, b)


def test_exact_workspace_and_patch(tmp_path):
    import subprocess

    src = tmp_path / "base"
    src.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    (src / "ok").write_bytes(b"one\n")
    (work / "ok").write_bytes(b"one\r\ntwo")
    files, allowed = tasks.collect(src, work, [])
    assert not allowed
    patch = tmp_path / "change.patch"
    tasks.save_patch(src, files, patch)
    subprocess.run(["git", "apply", patch], cwd=src, check=True)
    assert (src / "ok").read_bytes() == (work / "ok").read_bytes()


@pytest.mark.parametrize("engine", ["ninfer", "hibana"])
async def test_real_runtime_shapes(engine):
    info = {
        "hibana": {
            "revision": "a" * 40,
            "context_length": 131072,
            "config": {"profile": "fast", "w3_decode": False, "model_path": "/private"},
            "w3_warning": "missing /private",
            "w3_target_identity": {"source": "/private"},
            "speculative": {
                "algorithm": "mtp",
                "num_draft_tokens": 3,
                "accept_default": {"accept_top_k": 2, "accept_margin": 0.2},
            },
            "kv_cache_dtype": "float8_e4m3fn",
        },
        "ninfer": {
            "model": {"id": "m", "max_context": 131072, "kv_cache": "fp8", "max_concurrency": 4},
            "configuration": {
                "speculative.backend": "dflash",
                "speculative.draft_tokens": 5,
                "speculative.proposal_head": "full",
                "context_cache.prefix_reuse": False,
                "generation.sampling.top_k": 20,
                "generation.sampling.temperature": 0.6,
                "generation.sampling.presence_penalty": -1,
                "generation.sampling.min_p": False,
                "generation.sampling.frequency_penalty": "model",
                "key": "/private",
            },
        },
    }[engine]

    def endpoint(req):
        return httpx.Response(
            200, json={"data": [{"id": "m"}]} if req.url.path == "/v1/models" else info
        )

    p = config.Profile(
        url="http://test/v1", model="auto", engine=engine, weights="b" * 40, speculation="off"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(endpoint)) as client:
        obs = await config.discover(client, p)
    assert "/private" not in str(obs) and obs["context"] == 131072
    problems = config.conflicts(p, config.settings(p, True, 60), obs)
    assert "speculation" in problems
    if engine == "hibana":
        assert "weights" in problems and "w3_fallback" in problems
        assert obs["runtime_profile"] == "fast" and obs["runtime_accept_margin"] == 0.2
        assert obs["runtime_w3_decode"] is False and len(obs["runtime_w3_digest"]) == 64
    else:
        assert obs["runtime_context_cache_prefix_reuse"] is False
        assert obs["runtime_generation_sampling_top_k"] == 20
        assert obs["runtime_generation_sampling_temperature"] == 0.6
        assert obs["runtime_generation_sampling_presence_penalty"] == -1
        assert "runtime_generation_sampling_min_p" not in obs
        assert "runtime_generation_sampling_frequency_penalty" not in obs
        assert obs["runtime_speculative_draft_tokens"] == 5 and obs["runtime_max_concurrency"] == 4
    disabled = {"speculative": None, "configuration": {"speculative.backend": "none"}}
    assert config.runtime_fields(engine, disabled)["speculation"] == "off"
    assert config.runtime_fields(engine, {}) == {}


def test_pi_budget_losses_and_infrastructure():
    from spark_eval.pi import record_error

    a, b = candidate(), candidate()
    for r in (a, b):
        r.protocol = "full-v1"
        r.settings["timing"] = "pi-json-v1"
        r.attempts = r.attempts[:1]
    for error in ("pi_length", "pi_timeout", "pi_request_limit"):
        record_error(b, b.attempts[0], error)
        report = history.compare(a, b)
        assert "lost 1" in report and error in report and "spark-eval recheck" in report
    record_error(b, b.attempts[0], "pi_setup")
    assert "unresolved 1" in history.compare(a, b)
    b = a.model_copy(deep=True)
    b.machine["engine_restarted"] = True
    assert "Insufficient evidence" in history.compare(a, b)


def test_runtime_conflicts_and_public_labels():
    p = config.Profile(url="http://test/v1", model="m", engine="ninfer")
    actual = {"runtime_context_cache_prefix_reuse": False, "runtime_speculative_backend": "dflash2"}
    declared = {"cache": "on", "speculation": "mtp"}
    assert set(config.conflicts(p, declared, actual | declared)) == {"cache", "speculation"}
    assert not config.conflicts(p, {"cache": "off", "speculation": "dflash2"}, actual)
    for label in ("sk-private", "HF_secret", "ghp_secret"):
        with pytest.raises(ValueError):
            config.Profile(url=p.url, model=p.model, weights=label)


def test_incremental_stability_checkpoint(tmp_path):
    r = candidate()
    r.protocol = "stability-v1"
    r.attempts = []
    save = history.checkpointer(tmp_path, r)
    path = tmp_path / ".local" / "running" / f"{r.id}.json"
    save()
    for trial in range(1, 6):
        r.attempts.extend(
            Attempt(case=case, trial=trial, status="pass") for case in ("cancel", "recovery")
        )
        save()
        save()
        assert Run.model_validate_json(path.read_bytes()).attempts == r.attempts[-2:]
    assert [
        Attempt.model_validate_json(row)
        for row in path.with_suffix(".jsonl").read_text().splitlines()
    ] == r.attempts[:-2]
    history.finish(tmp_path, r)
    assert not list(path.parent.iterdir()) and history.read(tmp_path, r.id) == r
