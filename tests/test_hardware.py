import json

import pytest
from typer.testing import CliRunner

from spark_eval import bandwidth, sensors
from spark_eval.cli import app


def test_sensors_ignore_unavailable_and_separate_busy_clock(monkeypatch):
    monkeypatch.setattr(sensors.inventory, "read", lambda _: "88000")
    monkeypatch.setattr(
        sensors.inventory,
        "probe",
        lambda *_: (
            "0, 71.2, 403, [N/A], 98, 45.1, Active, Not Active\n"
            "1, 49, 300, 2400, 3, 10, Not Active, Not Active\n"
            "private data\n"
        ),
    )
    metrics = sensors.extrema(sensors.sample())
    assert metrics["gpu_0_busy_sm_mhz_min"] == 403
    assert "gpu_1_busy_sm_mhz_min" not in metrics
    assert metrics["gpu_1_sm_mhz_max"] == 300
    assert "gpu_0_memory_mhz_max" not in metrics
    assert metrics["gpu_0_sw_thermal_slowdown_max"] == 1
    assert metrics["gpu_0_hw_thermal_slowdown_max"] == 0


def test_thermal_notices_are_scoped_and_sanitized(monkeypatch):
    def journal(args, **kwargs):
        assert args[args.index("-u") + 1] == "test.service"
        assert "@20.000000" in args and "@22.000000" in args
        return "[thermal] guard on\n[thermal] pacing GPU work private\nnot pacing GPU work\n"

    monkeypatch.setattr(sensors.subprocess, "check_output", journal)
    assert sensors.pacing("test.service", 20, 22) == {"service_pacing_notices": 1}
    assert sensors.pacing("--all", 20, 22) == {}


def test_stream_copy_counts_reads_and_writes_weighted_by_elapsed():
    rows = [{"copies": 5, "seconds": 1}, {"copies": 6, "seconds": 2}]
    result = bandwidth.summarize(rows, 512)
    assert result["sustained_gb_s"] == pytest.approx(11 * 2**30 / 3e9)
    assert result["median_gb_s"] == pytest.approx(4 * 2**30 / 1e9)


def test_diagnostics_separate_from_benchmark_history(tmp_path, monkeypatch):
    args = ["--root", str(tmp_path), "bandwidth", "--cuda", "--seconds", "3"]
    runner = CliRunner()
    monkeypatch.setattr(bandwidth.inventory, "machine", lambda: {"ram_mib": 1024})

    def fake(cuda, seconds, mib, workers):
        assert (cuda, seconds, mib, workers) == (True, 3, 512, 0)
        return {"sustained_gb_s": 100, "min_gb_s": 99, "max_gb_s": 101}

    monkeypatch.setattr(bandwidth, "measure", fake)
    assert runner.invoke(app, [*args, "--threads", "1"]).exit_code != 0
    assert runner.invoke(app, args).exit_code == 0
    assert not (tmp_path / "results").exists()
    (path,) = (tmp_path / "diagnostics").glob("*.json")
    assert json.loads(path.read_text())["machine"]["ram_mib"] == 1024
