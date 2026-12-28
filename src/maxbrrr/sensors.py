"""Local sensors only. Neither a hot board nor an idle clock proves throttling."""

import re
import subprocess
from pathlib import Path

from . import inventory

QUERY = "index,temperature.gpu,clocks.sm,clocks.mem,utilization.gpu,power.draw"
REASONS = ",clocks_event_reasons.sw_thermal_slowdown,clocks_event_reasons.hw_thermal_slowdown"


def sample() -> dict[str, int | float]:
    data: dict[str, int | float] = {}
    for path in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        raw = inventory.read(path).strip()
        if raw.isdecimal() and 0 < int(raw) <= 150000:
            data["hottest_zone_c"] = max(data.get("hottest_zone_c", 0), int(raw) / 1000)
    for query in (QUERY + REASONS, QUERY):
        raw = inventory.probe("nvidia-smi", "--query-gpu=" + query, "--format=csv,noheader,nounits")
        if raw:
            break
    for line in raw.splitlines():
        fields = [v.strip() for v in line.split(",")]
        if len(fields) not in (6, 8) or not re.fullmatch(r"[0-9]{1,3}", fields[0]):
            continue
        prefix = "gpu_" + fields[0] + "_"
        for key, value in zip(
            ("temp_c", "sm_mhz", "memory_mhz", "util_pct", "power_w"), fields[1:6], strict=True
        ):
            number = inventory.numeric(value)
            if number is not None:
                data[prefix + key] = number
        if data.get(prefix + "util_pct", 0) >= 80 and prefix + "sm_mhz" in data:
            data[prefix + "busy_sm_mhz"] = data[prefix + "sm_mhz"]
        for reason, value in zip(("sw", "hw"), fields[6:], strict=False):
            if value in ("Active", "Not Active"):
                data[prefix + reason + "_thermal_slowdown"] = int(value == "Active")
    return data


def extrema(values: dict[str, int | float]) -> dict[str, int | float]:
    out = {k + "_max": v for k, v in values.items()}
    out.update({k + "_min": v for k, v in values.items() if k.endswith("_mhz")})
    return out


def pacing(service: str, start: float, end: float) -> dict[str, int]:
    """Count VeloEngine notices within the run window. Repeated notices are not episodes."""
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]{0,254}", service) or start >= end:
        return {}
    try:
        log = subprocess.check_output(
            [
                "journalctl",
                "--user",
                "-u",
                service,
                "--since",
                f"@{start:.6f}",
                "--until",
                f"@{end:.6f}",
                "-o",
                "cat",
                "--no-pager",
                "--quiet",
                "--grep",
                r"^\[thermal\]",
                "-n",
                "1000",
            ],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}
    lines = log.splitlines()
    notices = sum(line.startswith("[thermal]") and "pacing GPU work" in line for line in lines)
    if not notices:
        return {}
    return {
        "service_pacing_notices": notices,
        **({"service_pacing_truncated": 1} if len(lines) >= 1000 else {}),
    }
