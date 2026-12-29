"""Synthetic service evidence, entirely offline."""

import hashlib
import json

import pytest
from typer.testing import CliRunner

from maxbrrr import history, sidecar
from maxbrrr.domain import Attempt, Run


@pytest.fixture
def capture():
    request = "ab" * 32
    sample = {"service": "private-service", "storage": "nfs", "manifest_sha256": "a" * 64}
    row = {
        "job": "repair.1",
        "body_sha256": request,
        "reasoning_tokens": 8,
        "forced_close": False,
        "accepted": 3,
        "drafted": 4,
    }
    payload = {
        "version": 1,
        "run": "simulated",
        "launch_id": "private-launch",
        "clock_error_ms": 50,
        "samples": [
            dict(sample, utc_ms=9000, memory_mib=512),
            dict(sample, utc_ms=21000, memory_mib=800),
        ],
        "requests": [dict(row, ordinal=1), dict(row, ordinal=2, forced_close=True)],
    }
    run = Run(
        id="simulated",
        created="1970-01-01T00:00:10Z",
        ended="1970-01-01T00:00:20Z",
        profile="demo",
        model="fake",
        engine="generic",
        evaluator="test",
        protocol="task-v1",
        settings={"timing": "pi-json-v1"},
        evidence={"launch_id": "private-launch"},
        attempts=[
            Attempt(
                case="repair",
                metrics={"bridge_requests": 2},
                request_hash=hashlib.sha256(bytes.fromhex(request * 2)).hexdigest(),
            )
        ],
    )
    return run, payload


def test_private_import(tmp_path, capture):
    run, payload = capture
    saved = tmp_path / "results/simulated.json"
    initial = run.model_dump_json()
    history.atomic(saved, initial)
    src = tmp_path / "sample.json"
    src.write_text(json.dumps(payload))
    cli = CliRunner()

    def invoke(*args):
        return cli.invoke(sidecar.app, list(args), obj=tmp_path)

    result = invoke("import", run.id, str(src))
    assert result.exit_code == 0, result.output
    assert "private" not in result.output and "repair" not in result.output
    assert result.output == invoke("report", run.id).output
    report = json.loads(result.output)
    assert report["issues"] == [] and report["draft_acceptance"] == 0.75
    assert report["forced_closes"] == 1 and report["reasoning_tokens"] == 16
    assert report["cached_tokens"] is None and report["peak_sampled_mib"] == 800
    assert invoke("import", run.id, str(src)).exit_code == 2
    assert saved.read_text() == initial


def test_gaps_and_incidents(capture):
    run, payload = capture
    payload["samples"][1].update(
        service="replacement",
        storage="local",
        manifest_sha256="b" * 64,
        utc_ms=32000,
        event="guard_stop",
    )
    payload["requests"].pop()
    report = sidecar.summary(run, sidecar.Sidecar.model_validate(payload))
    assert set(report["issues"]) == {
        "heartbeat_gap",
        "service_changed",
        "changed_storage",
        "changed_manifest_sha256",
        "guard_stop",
        "incomplete_request_coverage",
    }
    assert report["reasoning_tokens"] is None and report["forced_closes"] is None
    assert report["unmatched_jobs"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"reasoning_tokens": "1"},
        {"forced_close": 1},
        {"cached_tokens": -1},
        {"accepted": 5},
        {"raw": "sensitive"},
        {"ordinal": 2},
        {"body_sha256": "f" * 64},
        {"job": "other"},
    ],
)
def test_reject_bad_evidence(capture, changes):
    run, payload = capture
    payload["requests"][0].update(changes)
    with pytest.raises(ValueError):
        sidecar.summary(run, sidecar.Sidecar.model_validate(payload))


@pytest.mark.parametrize("key", ["launch_id", "run"])
def test_identity(capture, key):
    run, payload = capture
    payload[key] = "other"
    with pytest.raises(ValueError):
        sidecar.summary(run, sidecar.Sidecar.model_validate(payload))


def test_direct_clock_bound(capture):
    run, payload = capture
    run.settings["timing"] = "sse-read-v2"
    payload["requests"].pop()
    run.attempts[0].request_hash = payload["requests"][0]["body_sha256"]
    payload["clock_error_ms"] = 1100
    report = sidecar.summary(run, sidecar.Sidecar.model_validate(payload))
    assert report["issues"] == ["incomplete_window"]
    assert report["matched_requests"] == 1


def test_wrong_mount_and_budget(capture):
    run, payload = capture
    payload["expected_storage"] = "local"
    payload["expected_manifest_sha256"] = "0" * 64
    run.evidence["thinking_budget"] = 12288
    payload["requests"][1]["thinking_budget"] = 2048
    report = sidecar.summary(run, sidecar.Sidecar.model_validate(payload))
    assert set(report["issues"]) == {
        "unexpected_manifest_sha256",
        "unexpected_storage",
        "thinking_budget_mismatch",
    }
    assert report["requests_with_budget"] == 1


def test_optional_sidecar(tmp_path, capture):
    run, payload = capture
    path = tmp_path / ".local/sidecars/simulated.json"
    assert sidecar.issues(tmp_path, run) is None
    payload["samples"][0]["event"] = "oom"
    history.atomic(path, json.dumps(payload))
    assert sidecar.issues(tmp_path, run) == ["oom"]
    path.write_text("{}")
    with pytest.raises(ValueError):
        sidecar.issues(tmp_path, run)


def test_compare_measured_budget_to_request(capture):
    run, payload = capture
    run.evidence["thinking_budget"] = 12288
    run.settings["thinking_budget_tokens"] = 24576
    for request in payload["requests"]:
        request["thinking_budget"] = 24576
    report = sidecar.summary(run, sidecar.Sidecar.model_validate(payload))
    assert "thinking_budget_mismatch" not in report["issues"]
    payload["requests"][1]["thinking_budget"] = 12288
    report = sidecar.summary(run, sidecar.Sidecar.model_validate(payload))
    assert "thinking_budget_mismatch" in report["issues"]


def test_reduced_compaction_allowance_must_match_ordinal(capture):
    run, payload = capture
    run.settings["thinking_budget_tokens"] = 24576
    run.attempts[0].metrics["requested_thinking_2"] = 3072
    for request, budget in zip(payload["requests"], (24576, 3072), strict=True):
        request["thinking_budget"] = budget
    assert (
        "thinking_budget_mismatch"
        not in sidecar.summary(run, sidecar.Sidecar.model_validate(payload))["issues"]
    )
    payload["requests"][1]["thinking_budget"] = 24576
    assert (
        "thinking_budget_mismatch"
        in sidecar.summary(run, sidecar.Sidecar.model_validate(payload))["issues"]
    )
