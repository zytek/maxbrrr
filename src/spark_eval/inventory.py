"""Public hardware and software fields. Never include machine IDs or raw command output."""

import csv
import json
import os
import platform
import re
import subprocess
from collections import Counter
from datetime import datetime
from importlib.metadata import distributions, version
from pathlib import Path
from urllib.parse import urlsplit

from . import firmware
from .domain import Value, digest, utc

GPU_FIELDS = (
    "name",
    "compute_cap",
    "driver_version",
    "memory.total",
    "memory.free",
    "power.limit",
    "temperature.gpu",
    "utilization.gpu",
    "power.draw",
    "clocks.sm",
)
PACKAGES = {
    "vllm",
    "torch",
    "triton",
    "sglang",
    "transformers",
    "flashinfer-python",
    "nvidia-cuda-runtime",
    "nvidia-cuda-runtime-cu12",
    "nvidia-cuda-runtime-cu13",
    "nvidia-nccl-cu12",
    "nvidia-nccl-cu13",
    "xformers",
    "torchvision",
    "numpy",
}
BASE = {
    "inventory_version",
    "captured_at",
    "arch",
    "kernel",
    "os",
    "os_version",
    "os_id",
    "os_build",
    "system_vendor",
    "system_product",
    "system_family",
    "cpu_logical",
    "cpu_available",
    "cpu_physical",
    "cpu_models",
    "ram_mib",
    "swap_mib",
    "gpu_count",
    "driver_version",
    "cuda_driver_api",
    "cuda_toolkit",
    "python",
    "evaluator_package",
    "engine_python",
    "drm_count",
}
DYNAMIC = {"temperature.gpu", "utilization.gpu", "memory.free", "power.draw", "clocks.sm"}


def text(value: str | None):
    if (
        not value
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 ._+():,@-]{0,191}", value)
        or re.search(
            r"(sk-|hf_|Bearer |(?:[a-f0-9]{2}[:-]){5}[a-f0-9]{2}|\S@\S|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|[a-f0-9]{24,})",
            value,
            re.IGNORECASE,
        )
    ):
        return None
    return value


def read(path: Path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return ""


def probe(*args: str) -> str:
    try:
        return subprocess.check_output(
            args, timeout=3, text=True, stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"}
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def numeric(raw: str):
    if re.fullmatch(r"\d{1,15}", raw):
        return int(raw)
    if re.fullmatch(r"\d{1,15}\.\d{1,12}", raw):
        return float(raw)
    return None


def gpu_inventory() -> dict[str, Value]:
    data: dict[str, Value] = {
        "gpu_count": None,
        "driver_version": None,
        "cuda_driver_api": None,
        "cuda_toolkit": None,
    }
    fields = GPU_FIELDS
    out = probe("nvidia-smi", "--query-gpu=" + ",".join(fields), "--format=csv,noheader,nounits")
    if not out:
        fields = ("name", "driver_version", "memory.total")
        out = probe(
            "nvidia-smi", "--query-gpu=" + ",".join(fields), "--format=csv,noheader,nounits"
        )
    rows = [
        row
        for row in csv.reader(out.splitlines(), skipinitialspace=True)
        if len(row) == len(fields)
    ]
    if rows:
        data["gpu_count"] = len(rows)
        for i, row in enumerate(rows):
            values = dict(zip(fields, row, strict=True))
            for field in GPU_FIELDS:
                raw = values.get(field, "").strip()
                value = (
                    text(raw)
                    if field in ("name", "driver_version", "compute_cap")
                    else numeric(raw)
                )
                data[f"gpu_{i}_{field}"] = value
                if i == 0 and field == "driver_version":
                    data[field] = value
        if m := re.search(r"CUDA (?:UMD )?Version:\s*([0-9.]+)", probe("nvidia-smi")):
            data["cuda_driver_api"] = m[1]
    if m := re.search(r"release [\d.]+, V([\d.]+)", probe("nvcc", "--version")):
        data["cuda_toolkit"] = m[1]
    cards = []
    for device in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        vendor = read(device / "vendor")
        model = read(device / "device")
        if all(re.fullmatch("0x[0-9a-f]{4}", v) for v in (vendor, model)):
            cards.append(vendor + ":" + model)
    data["drm_count"] = len(cards) or None
    for i, card in enumerate(cards):
        data[f"drm_{i}_pci"] = card
    return data


def machine() -> dict[str, Value]:
    try:
        system = platform.freedesktop_os_release()
    except (OSError, UnicodeError):
        system = {}
    data: dict[str, Value] = {
        "inventory_version": 1,
        "captured_at": utc(),
        "arch": text(platform.machine()),
        "kernel": text(platform.release()),
        "os": text(system.get("NAME")) or text(platform.system()),
        "os_version": text(system.get("VERSION_ID"))
        or text(platform.mac_ver()[0] or platform.win32_ver()[0]),
        "os_id": text(system.get("ID")),
        "os_build": text(system.get("BUILD_ID")),
        "python": text(platform.python_version()),
        "evaluator_package": text(version("spark-eval")),
        "cpu_logical": os.cpu_count(),
        "cpu_available": os.process_cpu_count()
        if hasattr(os, "process_cpu_count")
        else os.cpu_count(),
        "cpu_physical": None,
        "cpu_models": None,
        "ram_mib": None,
        "swap_mib": None,
    }
    for field, name in (
        ("vendor", "sys_vendor"),
        ("product", "product_name"),
        ("family", "product_family"),
    ):
        data["system_" + field] = text(read(Path("/sys/class/dmi/id") / name))
    models: Counter[str] = Counter()
    cores = set()
    for line in probe("lscpu", "-p=CPU,SOCKET,CORE,MODELNAME").splitlines():
        cpu, _, _, model = (line + ",,,").split(",", 3)
        if not cpu.isdigit():
            continue
        if name := text(model.rstrip(",")):
            models[name] += 1
        cores.add(read(Path("/sys/devices/system/cpu") / f"cpu{cpu}" / "topology/core_cpus_list"))
    if cores and "" not in cores:
        data["cpu_physical"] = len(cores)
    if not models:
        for value in re.findall(
            r"^model name\s*:\s*(.+)$", read(Path("/proc/cpuinfo")), re.MULTILINE
        ):
            if name := text(value.strip()):
                models[name] += 1
    if platform.system() == "Darwin":
        data["cpu_physical"] = numeric(probe("sysctl", "-n", "hw.physicalcpu").strip())
        data["cpu_models"] = text(probe("sysctl", "-n", "machdep.cpu.brand_string").strip())
    data["cpu_models"] = (
        data["cpu_models"]
        or text(", ".join(f"{n} threads {k}" for k, n in sorted(models.items())))
        or text(platform.processor())
    )
    for key, field in (("MemTotal", "ram_mib"), ("SwapTotal", "swap_mib")):
        if m := re.search(rf"^{key}:\s+(\d+) kB", read(Path("/proc/meminfo")), re.MULTILINE):
            data[field] = int(m[1]) // 1024
    if data["ram_mib"] is None and (raw := probe("sysctl", "-n", "hw.memsize").strip()).isdigit():
        data["ram_mib"] = int(raw) // 2**20
    data.update(gpu_inventory())
    count = data.get("gpu_count")
    data.update(firmware.collect(read, probe, count if type(count) is int else 0))
    return data


def engine_env(path: Path) -> dict[str, Value]:
    """Read distribution metadata without importing the engine or running its interpreter."""
    data: dict[str, Value] = {}
    cfg = read(path / "pyvenv.cfg")
    if m := re.search(r"^version(?:_info)?\s*=\s*([0-9.]+)", cfg, re.MULTILINE):
        data["engine_python"] = m[1]
    sites = list(path.glob("lib/python*/site-packages")) + list(path.glob("Lib/site-packages"))
    if len(sites) != 1:
        raise ValueError("ambiguous environment")
    for dist in distributions(path=[str(sites[0])]):
        name = (dist.metadata.get("Name") or "").lower().replace("_", "-")
        if name in PACKAGES:
            data["package_" + name] = text(dist.version)
    return data


def approved(key: str):
    return (
        firmware.approved(key)
        or key in BASE
        or key.removeprefix("package_") in PACKAGES
        and key.startswith("package_")
        or bool(re.fullmatch(r"drm_\d+_pci", key))
        or bool(re.fullmatch(r"gpu_\d+_.+", key) and key.split("_", 2)[2] in GPU_FIELDS)
    )


def valid_field(key: str, value: object) -> bool:
    if key.startswith("firmware_"):
        return firmware.valid(key, value)
    if not approved(key):
        return False
    if key == "inventory_version":
        return type(value) is int and value == 1
    if key == "captured_at":
        if not isinstance(value, str) or not text(value):
            return False
        try:
            return datetime.fromisoformat(value).tzinfo is not None
        except ValueError:
            return False
    if value is None:
        return True
    if key in {
        "cpu_physical",
        "cpu_logical",
        "cpu_available",
        "ram_mib",
        "swap_mib",
        "gpu_count",
        "drm_count",
    }:
        return type(value) is int and 0 <= value < 2**53
    if key.startswith("gpu_") and not key.endswith(("_name", "_compute_cap", "_driver_version")):
        return type(value) in (float, int) and numeric(str(value)) is not None
    if not isinstance(value, str) or not text(value):
        return False
    if key.startswith("drm_"):
        return bool(re.fullmatch("0x[0-9a-f]{4}:0x[0-9a-f]{4}", value))
    if (
        key.startswith("package_")
        or key.endswith(("driver_version", "compute_cap"))
        or key
        in {"engine_python", "python", "cuda_driver_api", "cuda_toolkit", "evaluator_package"}
    ):
        return bool(re.fullmatch(r"[0-9][0-9a-zA-Z.+_-]*", value))
    return True


def attach(client: dict[str, Value], url: str, spec: Path | None):
    if spec:
        raw = json.loads(spec.read_bytes())
        if (
            not isinstance(raw, dict)
            or raw.get("inventory_version") != 1
            or not raw.get("captured_at")
        ):
            raise ValueError("invalid server inventory")
        for key, value in raw.items():
            if not valid_field(key, value):
                raise ValueError("invalid server inventory")
        client.update({"server_" + k: v for k, v in raw.items()})
        client["server_source"] = "operator_snapshot"
        client["server_digest"] = digest(raw)
    else:
        client["server_source"] = (
            "loopback_unverified"
            if urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")
            else "remote_unknown"
        )
    return client


def dimensions(data: dict[str, Value]):
    return {
        key: v
        for key, v in data.items()
        if (approved(key.removeprefix("server_")) or key == "server_source")
        and not key.endswith("captured_at")
        and not key.endswith(tuple(DYNAMIC))
    }


def report(data: dict[str, Value]) -> str:
    if "inventory_version" not in data:
        return ""
    rows = [
        "## Machine inventory",
        "",
        "Client observations describe the evaluator host. Server snapshots are operator declarations. GPU fields count NVIDIA devices visible to nvidia-smi. DRM fields identify Linux graphics devices. Missing values are unknown.",
        "",
        "| Field | Client | Server |",
        "|---|---|---|",
    ]
    fields = {key.removeprefix("server_") for key in data if approved(key.removeprefix("server_"))}
    for key in sorted(fields):
        pair = [data.get(k) for k in (key, "server_" + key)]
        rows.append(f"| {key} | " + " | ".join("—" if v is None else str(v) for v in pair) + " |")
    rows.append("\nServer source · " + str(data.get("server_source", "unknown")))
    return "\n".join(rows)
