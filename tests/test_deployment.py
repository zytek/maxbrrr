"""Private operator export and offline serving-host assessment."""

import json

import pytest
from typer.testing import CliRunner

from spark_eval import deployment, history
from spark_eval.domain import Attempt, Run


@pytest.fixture
def run():
    return Run(
        id="simulated",
        created="1970-01-01T00:00:10Z",
        ended="1970-01-01T00:00:20Z",
        profile="demo",
        model="fake",
        engine="generic",
        evaluator="test",
        protocol="context-curve-v1",
        settings={"context": 8192},
        evidence={"launch_id": "private-launch", "runtime_context": 8192},
        duration_s=8,
        attempts=[
            Attempt(
                case="repair",
                status="pass",
                target=4096,
                metrics={"input_tokens": 4000, "output_tokens": 10, "requests": 1},
            ),
            Attempt(
                case="edit",
                status="fail",
                target=6144,
                metrics={"input_tokens": 6144, "output_tokens": 10, "requests": 1},
            ),
        ],
        machine={
            "server_source": "loopback_unverified",
            "ram_mib": 2048,
            "host_available_kib_min": 1024,
            "host_swap_used_kib_max": 2048,
            "host_samples": 10,
            "host_pswpout": 2,
            "host_pswpin": 0,
            "host_memory_psi_full_us": 10,
            "host_oom_kill": 0,
            "service_sampled_bytes_max": 16 * 2**20,
            "service_lifetime_peak_bytes_max": 32 * 2**20,
        },
    )


@pytest.fixture
def evidence(run):
    return {
        "version": 1,
        "run": run.id,
        "launch_id": run.evidence["launch_id"],
        "created": run.created,
        "ended": run.ended,
        "host": "server",
        "ram_mib": 16384,
        "idle_mib": 128,
        "load_peak_mib": 10240,
        "steady_mib": 8000,
        "kv_mib": 1024,
        "model_mib": 7000,
        "quantization": "Q4_K_M",
        "backend": "cuda",
        "load_s": 12.5,
        "warmup_s": 0.1,
        "energy_scope": "system",
        "energy_j": 160,
        "swap_used_mib": 16,
        "swap_in_pages": 0,
        "swap_out_pages": 0,
        "full_stall_us": 0,
        "oom_kills": 0,
        "clock_error_ms": 50,
        "samples": [
            {"utc_ms": 10100, "available_mib": 2048},
            {"utc_ms": 19900, "available_mib": 512},
        ],
    }


def invoke(root, run, source=None, as_json=True):
    history.atomic(root / "results" / f"{run.id}.json", run.model_dump_json())
    args = ["report", run.id]
    if source is not None:
        path = root / "operator.json"
        path.write_text(source if isinstance(source, str) else json.dumps(source))
        args = ["import", run.id, str(path)]
    if as_json:
        args.append("--as-json")
    return CliRunner().invoke(deployment.app, args, obj=root)


def test_import_and_recheck(tmp_path, run, evidence):
    result = invoke(tmp_path, run, evidence)
    assert result.exit_code == 0, result.output
    assert "private-launch" not in result.output
    assert (tmp_path / "results/simulated.json").read_text() == run.model_dump_json()
    assert (tmp_path / ".local/deployments/simulated.json").stat().st_mode & 0o077 == 0
    assert result.output == invoke(tmp_path, run).output
    report = json.loads(result.output)
    assert report["status"] == "observed" and report["issues"] == []
    assert report["peak_mib"] == 15872 and report["headroom_mib"] == 512
    assert report["memory_source"] == "operator" and report["max_gap_ms"] == 9900
    assert report["service_peak_mib"] is None
    assert report["evaluator"]["headroom_mib"] == 1
    assert report["verified_context"] == 4000 and report["declared_context"] == 8192
    for key in (
        "model_mib",
        "idle_mib",
        "load_peak_mib",
        "steady_mib",
        "kv_mib",
        "load_s",
        "warmup_s",
        "energy_j",
        "energy_scope",
        "quantization",
        "backend",
    ):
        assert report[key] == evidence[key]
    assert "observed" in invoke(tmp_path, run, as_json=False).output
    assert invoke(tmp_path, run, evidence).exit_code == 2
    run.model = "changed"
    assert invoke(tmp_path, run).exit_code == 2


def test_unbound_host_and_estimate(tmp_path, run, evidence):
    report = deployment.summary(tmp_path, run)
    assert report["status"] == "unknown"
    assert report["evaluator"]["swap_out_pages"] == 2
    assert all(
        report[k] is None
        for k in (
            "ram_mib",
            "peak_mib",
            "service_peak_mib",
            "swap_out_pages",
            "energy_j",
            "verified_concurrency",
        )
    )
    run.machine["server_ram_mib"] = 1024
    src = {k: evidence[k] for k in ("version", "run", "launch_id", "created", "ended", "host")}
    report = json.loads(invoke(tmp_path, run, dict(src, estimated_peak_mib=2048)).output)
    assert report["estimated_headroom_mib"] == -1024 and report["status"] == "estimated_only"
    assert report["peak_mib"] is None


def test_local_telemetry_only_when_confirmed(tmp_path, run, evidence):
    src = {k: evidence[k] for k in ("version", "run", "launch_id", "created", "ended")}
    src["host"] = "evaluator"
    run.settings["runner"] = "lima-v1"
    assert invoke(tmp_path, run, src).exit_code == 2
    run.settings.pop("runner")
    report = json.loads(invoke(tmp_path, run, src).output)
    assert report["status"] == "pressure" and report["memory_source"] == "local"
    assert set(report["issues"]) == {"swap_activity", "memory_stall"}
    assert report["peak_mib"] == 2047 and report["service_peak_mib"] == 16
    assert report["swap_used_mib"] == 2 and report["swap_in_pages"] == 0


def test_partial_memory_with_missing_counters(tmp_path, run, evidence):
    evidence.update(clock_error_ms=3500, swap_in_pages=None)
    report = json.loads(invoke(tmp_path, run, evidence).output)
    assert report["peak_mib"] == 15872 and report["status"] == "incomplete"
    assert {"incomplete_pressure_counters", "memory_sample_gap"} <= set(report["issues"])


def test_imported_incident(tmp_path, run, evidence):
    evidence.update(event="guard_stop", oom_kills=1)
    report = json.loads(invoke(tmp_path, run, evidence).output)
    assert report["status"] == "incident" and report["verified_context"] is None
    assert set(report["issues"]) == {"guard_stop", "host_oom"}


def test_service_memory_never_substituted_for_host(tmp_path, run):
    side = {
        "version": 1,
        "run": run.id,
        "launch_id": "private-launch",
        "clock_error_ms": 0,
        "samples": [
            {"utc_ms": 9500, "service": "engine", "memory_mib": 128},
            {"utc_ms": 20500, "service": "engine", "memory_mib": 512, "event": "oom"},
        ],
        "requests": [],
    }
    path = tmp_path / ".local/sidecars/simulated.json"
    history.atomic(path, json.dumps(side))
    report = deployment.summary(tmp_path, run)
    assert report["service_peak_mib"] == 512 and report["peak_mib"] is None
    assert report["status"] == "incident" and "oom" in report["issues"]
    side["launch_id"] = "other"
    history.atomic(path, json.dumps(side))
    with pytest.raises(ValueError, match="Invalid deployment"):
        deployment.summary(tmp_path, run)


def test_verified_load_requires_successful_overlap(tmp_path, run):
    run.attempts[0].flags.append("off_target")
    assert deployment.summary(tmp_path, run)["verified_context"] is None
    run.attempts[0].flags.clear()
    run.protocol = "parallel-speed-v1"
    run.settings["concurrency"] = 2
    run.evidence["client_peak"] = 2
    assert deployment.summary(tmp_path, run)["verified_concurrency"] is None
    run.attempts[1].status = "pass"
    assert deployment.summary(tmp_path, run)["verified_concurrency"] == 2
    run.machine["engine_restarted"] = True
    report = deployment.summary(tmp_path, run)
    assert report["verified_concurrency"] is None and report["status"] == "incident"


@pytest.mark.parametrize(
    "override",
    [
        {"version": True},
        {"ram_mib": False},
        {"run": "wrong"},
        {"launch_id": "wrong"},
        {"created": "1970-01-01T00:00:11Z"},
        {"ended": None},
        {"model_mib": "1"},
        {"energy_j": float("inf")},
        {"backend": "sk-secret"},
        {"free_text": "secret"},
        {"energy_scope": None},
        {"energy_j": -1},
        {"clock_error_ms": None},
        {"idle_mib": 20000},
        {"samples": [{"utc_ms": 12000, "available_mib": 1}] * 2},
        {"samples": [{"utc_ms": 9000, "available_mib": 1}, {"utc_ms": 19000, "available_mib": 2}]},
        {
            "samples": [
                {"utc_ms": 11000, "available_mib": 17000},
                {"utc_ms": 19000, "available_mib": 2},
            ]
        },
    ],
)
def test_bad_exports_refused(tmp_path, run, evidence, override):
    result = invoke(tmp_path, run, evidence | override)
    assert result.exit_code == 2 and "secret" not in result.output
    assert not (tmp_path / ".local/deployments").exists()


def test_identity_and_destination(tmp_path, run, evidence):
    run.machine["server_ram_mib"] = 1234
    assert invoke(tmp_path, run, evidence).exit_code == 2
    run.machine.clear()
    assert invoke(tmp_path, run, '{"run":"secret",' + json.dumps(evidence)[1:]).exit_code == 2
    (tmp_path / ".local").symlink_to(tmp_path, target_is_directory=True)
    assert invoke(tmp_path, run, evidence).exit_code == 2
    assert not (tmp_path / "deployments").exists()


def test_local_conflicting_export_cannot_hide_oom(tmp_path, run, evidence):
    run.machine["host_oom_kill"] = 1
    src = {k: evidence[k] for k in ("version", "run", "launch_id", "created", "ended", "oom_kills")}
    src["host"] = "evaluator"
    report = json.loads(invoke(tmp_path, run, src).output)
    assert report["status"] == "incident" and report["oom_kills"] == 1
    assert "counter_disagreement" in report["issues"]


def test_clustered_samples_and_impossible_stall(tmp_path, run, evidence):
    evidence["samples"][1]["utc_ms"] = 10101
    assert invoke(tmp_path, run, evidence | {"full_stall_us": 11_000_000}).exit_code == 2
    report = json.loads(invoke(tmp_path, run, evidence).output)
    assert report["status"] == "incomplete" and "incomplete_memory_window" in report["issues"]


def test_local_lower_headroom_survives_import(tmp_path, run, evidence):
    run.machine.update(
        ram_mib=16384, host_available_kib_min=0, host_pswpout=0, host_memory_psi_full_us=0
    )
    evidence.update(host="evaluator", swap_used_mib=2)
    report = json.loads(invoke(tmp_path, run, evidence).output)
    assert report["status"] == "pressure" and report["memory_source"] == "local"
    assert report["headroom_mib"] == 0 and report["peak_mib"] == 16384
    assert set(report["issues"]) == {"lower_local_headroom", "no_headroom"}


def test_negative_usage_or_duration_cannot_verify_concurrency(tmp_path, run):
    run.protocol = "parallel-speed-v1"
    run.settings["concurrency"] = 2
    run.evidence["client_peak"] = 2
    run.attempts[1].status = "pass"
    for field in ("requests", "output_tokens", "input_tokens"):
        metrics = run.attempts[0].metrics
        saved = metrics[field]
        metrics[field] = -1
        assert deployment.summary(tmp_path, run)["verified_concurrency"] is None
        metrics[field] = saved
    run.duration_s = -1
    assert deployment.summary(tmp_path, run)["verified_concurrency"] is None


def test_changed_service_manifest_invalidates_context(tmp_path, run):
    side = {
        "version": 1,
        "run": run.id,
        "launch_id": "private-launch",
        "clock_error_ms": 0,
        "samples": [
            {"utc_ms": 9500, "service": "engine", "manifest_sha256": "a" * 64},
            {"utc_ms": 20500, "service": "engine", "manifest_sha256": "b" * 64},
        ],
        "requests": [],
    }
    history.atomic(tmp_path / ".local/sidecars/simulated.json", json.dumps(side))
    report = deployment.summary(tmp_path, run)
    assert "changed_manifest_sha256" in report["issues"]
    assert report["verified_context"] is None
