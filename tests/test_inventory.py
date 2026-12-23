import json

import pytest
from typer.testing import CliRunner

from spark_eval import history, inventory
from spark_eval.cli import app
from spark_eval.domain import Run


def test_inventory(monkeypatch, tmp_path):
    def probe(*args):
        if args[0] == "lscpu":
            return "0,0,0,Core A\n1,0,0,Core A\n2,0,1,Core B"
        if args[0] == "nvidia-smi":
            if len(args) == 1:
                return "secret_host CUDA UMD Version: 13.5"
            return "NVIDIA GB10, 12.1, 620.85.02, [N/A], [N/A], N/A, 50, 20, 12, 2144\nNVIDIA A100, 8.0, 620.85.02, 40000, 30000, 250, 45, 50, 120, 1150"
        return "Cuda compiler, release 13.2, V13.2.72"

    monkeypatch.setattr(inventory, "probe", probe)

    def read(path):
        if path.name == "meminfo":
            return "MemTotal: 1048576 kB\nSwapTotal: 0 kB"
        if path.name == "core_cpus_list":
            return "2" if "cpu2" in path.parts else "0-1"
        return ""

    monkeypatch.setattr(inventory, "read", read)
    data = inventory.machine()
    assert data["cpu_physical"] == 2
    assert data["cpu_models"] == "2 threads Core A, 1 threads Core B"
    assert data["ram_mib"] == 1024 and data["swap_mib"] == 0
    assert data["cuda_driver_api"] == "13.5" and data["cuda_toolkit"] == "13.2.72"
    assert data["gpu_count"] == 2 and data["gpu_0_memory.total"] is None
    assert data["gpu_1_memory.total"] == 40000
    assert "secret_host" not in str(data)
    snapshot = tmp_path / "test.json"
    snapshot.write_text(json.dumps(data))
    remote = inventory.attach({"inventory_version": 1}, "http://example.test", snapshot)
    assert remote["server_gpu_1_name"] == "NVIDIA A100" and "gpu_1_name" not in remote
    assert "server_gpu_1_power.draw" not in inventory.dimensions(remote)
    assert "NVIDIA A100" in inventory.report(remote)
    assert inventory.attach({}, "https://example.test", None)["server_source"] == "remote_unknown"
    assert inventory.attach({}, "http://localhost", None)["server_source"] == "loopback_unverified"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("hostname", "secret"),
        ("system_vendor", "person@example.com"),
        ("gpu_0_name", "/home/name"),
        ("cpu_logical", "abcd"),
        ("captured_at", "yesterday"),
        ("kernel", "foo_sk-secret"),
        ("system_product", "82aece4c-9fb5-47f0-b120-5682302a315b"),
    ],
)
def test_bad_snapshot(key, value, tmp_path):
    snap = tmp_path / "bad"
    snap.write_text(
        json.dumps({"captured_at": "2026-01-01T10:00:00+00:00", "inventory_version": 1, key: value})
    )
    with pytest.raises(ValueError):
        inventory.attach({}, "http://localhost", snap)


def test_no_gpu_and_static_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(inventory, "probe", lambda *args: "")
    monkeypatch.setattr(
        inventory, "read", lambda path: "model name : Processor V" if path.name == "cpuinfo" else ""
    )
    assert inventory.machine()["gpu_count"] is None
    assert "Processor V" in inventory.machine()["cpu_models"]
    monkeypatch.undo()
    env = tmp_path / "env"
    base = env / "lib/python3.13/site-packages"
    (base / "torch-2.0.dist-info").mkdir(parents=True)
    (base / "torch-2.0.dist-info/METADATA").write_text("Name: torch\nVersion: 2.0+cu123\n")
    (env / "pyvenv.cfg").write_text("version = 3.13.5\n")
    assert inventory.engine_env(env) == {"engine_python": "3.13.5", "package_torch": "2.0+cu123"}
    output = tmp_path / "spec.json"
    args = ["machine", "--python-env", str(env), "--save", str(output)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0 and str(env) not in result.output
    assert inventory.attach({}, "http://localhost", output)["server_package_torch"] == "2.0+cu123"
    assert CliRunner().invoke(app, args).exit_code == 2


def test_drift():
    r = Run(
        profile="a",
        engine="generic",
        model="model",
        settings={"purpose": "validation"},
        protocol="speed-v1",
        evaluator="e",
        attempts=[],
        machine={"inventory_version": 1, "driver_version": "610.1"},
    )
    b = r.model_copy(deep=True)
    b.machine["driver_version"] = "620.2"
    assert "machine.driver_version" in history.compare(r, b)
    assert "validation only" in history.eligibility(r)


def test_mac_addresses_are_private():
    for value in ("aa:bb:cc:dd:ee:ff", "NIC 00-11-22-33-44-55"):
        assert inventory.text(value) is None
