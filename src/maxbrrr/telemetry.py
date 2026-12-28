"""Optional whole-run observations. Raw scrapes, labels and log lines stay private."""

import asyncio
import json
import os
import re
import stat
import subprocess
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from . import sensors
from .config import Profile
from .domain import Run, Value

PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
LIMIT = 2**22
ENDPOINTS = {
    "vllm": "/metrics",
    "ninfer": "/metrics",
    "sglang": "/metrics",
    "hibana": "/get_server_info",
}
# Counter keys become deltas. Gauges carry an explicit sampling suffix.
PROM = {
    "vllm": {
        "vllm:spec_decode_num_drafts_total": "draft_rounds",
        "vllm:spec_decode_num_draft_tokens_total": "drafted",
        "vllm:spec_decode_num_accepted_tokens_total": "accepted",
        "vllm:spec_decode_num_verified_tokens_total": "verified",
        "vllm:prompt_tokens_total": "prompt_tokens",
        "vllm:prompt_tokens_cached_total": "cached_tokens",
        "vllm:generation_tokens_total": "generation_tokens",
        "vllm:request_prefill_time_seconds_sum": "request_prefill_s",
        "vllm:request_decode_time_seconds_sum": "request_decode_s",
        "vllm:prefix_cache_queries_total": "prefix_queries",
        "vllm:prefix_cache_hits_total": "prefix_hits",
        "vllm:num_preemptions_total": "preemptions",
        "vllm:num_requests_waiting": "waiting_max",
        "vllm:num_requests_running": "running_max",
        "vllm:kv_cache_usage_perc": "kv_usage_max",
    },
    "ninfer": {
        "ninfer_server_start_time_seconds": "start_time",
        "ninfer_spec_decode_rounds_total": "verification_rounds",
        "ninfer_spec_decode_proposed_tokens_total": "proposed",
        "ninfer_spec_decode_draft_tokens_total": "verified",
        "ninfer_spec_decode_accepted_tokens_total": "accepted",
        "ninfer_spec_decode_committed_draft_tokens_total": "committed_drafts",
        "ninfer_spec_decode_bypass_steps_total": "bypass_steps",
        "ninfer_spec_decode_fallback_steps_total": "fallback_steps",
        "ninfer_prompt_tokens_total": "prompt_tokens",
        "ninfer_prompt_tokens_cached_total": "cached_tokens",
        "ninfer_prefill_tokens_total": "computed_prefill_tokens",
        "ninfer_decode_tokens_total": "decode_tokens",
        "ninfer_decode_row_rounds_total": "decode_row_rounds",
        "ninfer_generation_tokens_total": "generation_tokens",
        "ninfer_preemptions_total": "preemptions",
        "ninfer_request_queue_seconds_sum": "request_queue_s",
        "ninfer_requests_running": "running_max",
        "ninfer_requests_waiting": "waiting_max",
        "ninfer_context_kv_page_groups": "kv_page_groups_max",
    },
    "sglang": {
        "sglang:prompt_tokens_total": "prompt_tokens",
        "sglang:generation_tokens_total": "generation_tokens",
        "sglang:num_queue_reqs": "queued_max",
        "sglang:num_running_reqs": "running_max",
        "sglang:cache_hit_rate": "cache_hit_rate_last",
        "sglang:token_usage": "token_usage_max",
        "sglang:spec_accept_length": "spec_accept_length_last",
        "sglang:spec_accept_rate": "spec_accept_rate_last",
    },
}
HIBANA = {
    "scheduler": ("prefill_tokens", "decode_tokens", "decode_steps", "retractions"),
    "scheduler.cache": ("hits", "misses", "evictions"),
    "spec_stats": ("accepted", "proposed", "emitted", "rounds", "relaxed_accepts"),
}
Numbers = dict[str, int | float]


def _hibana(body: bytes) -> Numbers:
    data = json.loads(body)
    out = {}
    for path, keys in HIBANA.items():
        group = data
        for part in path.split("."):
            group = group.get(part) if isinstance(group, dict) else None
        if not isinstance(group, dict):
            continue
        gauges = {"scheduler": ("running", "queued"), "scheduler.cache": ("cached_tokens",)}
        for key in (*keys, *gauges.get(path, ())):
            value = group.get(key)
            if type(value) is int and 0 <= value <= 2**63:
                prefix = "cache_" if path.endswith(".cache") and key in keys else ""
                out[prefix + key + ("" if key in keys else "_max")] = value
    return out


def _prom(engine: str, body: bytes, series: dict[str, str | None]) -> Numbers:
    """Compare only like-labelled samples. Never persist Prometheus label values."""
    names = PROM[engine] | {"process_start_time_seconds": "start_time"}
    out = {}
    seen: set[str] = set()
    for line in body.decode().splitlines():
        if line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w:]+)(?:\{(.*)\})?\s+([0-9.eE+\-]+)", line)
        if not match:
            continue
        name, labels, raw = match.groups()
        key = names.get(name)
        if engine == "ninfer" and name == "ninfer_execution_elapsed_seconds_total":
            key = {
                'kind="prefill"': "execution_prefill_s",
                'kind="decode"': "execution_decode_s",
            }.get(labels)
        if labels and (pos := re.search(r'(?:^|,)position="(\d{1,2})"(?:,|$)', labels)):
            if engine == "vllm" and name in {
                "vllm:spec_decode_num_draft_tokens_per_pos_total",
                "vllm:spec_decode_num_accepted_tokens_per_pos_total",
                "vllm:spec_decode_num_verified_tokens_per_pos_total",
            }:
                key = (
                    "drafted"
                    if "_draft_" in name
                    else "accepted"
                    if "_accepted_" in name
                    else "verified"
                )
                key += "_pos_" + pos[1]
            if engine == "ninfer" and name == "ninfer_spec_decode_position_tokens_total":
                kind = re.search(r'(?:^|,)kind="(attempted|accepted)"(?:,|$)', labels)
                if kind:
                    key = kind[1] + "_pos_" + pos[1]
        if key:
            value = float(raw)
            identity = labels or ""
            if key in seen or series.setdefault(key, identity) != identity:
                # A multi-pool, multi-model or changed series is ambiguous.
                series[key] = None
                out.pop(key, None)
                continue
            seen.add(key)
            if 0 <= value <= 1e24:
                if value.is_integer():
                    out[key] = int(value)
                elif key.endswith(("_s", "_max", "_last")) or key == "start_time":
                    out[key] = value
    return out


def _rates(engine: str, counts: Numbers):
    def ratio(key, numerator, denominator, bonus=0):
        if numerator in counts and counts.get(denominator):
            counts[key] = bonus + counts[numerator] / counts[denominator]

    if engine == "vllm":
        ratio("accepted_per_drafted", "accepted", "drafted")
        ratio("mean_acceptance_length", "accepted", "draft_rounds", 1)
        ratio("prefix_hit_rate", "prefix_hits", "prefix_queries")
    elif engine == "ninfer":
        ratio("accepted_per_proposed", "accepted", "proposed")
        ratio("accepted_per_verified", "accepted", "verified")
        ratio("decode_tokens_per_row_round", "decode_tokens", "decode_row_rounds")
    elif engine == "hibana":
        ratio("accepted_per_proposed", "accepted", "proposed")
        ratio("emitted_per_batch_round", "emitted", "rounds")

    for key in list(counts):
        if key.startswith("accepted_pos_"):
            pos = key.removeprefix("accepted_pos_")
            if engine == "vllm":
                ratio("per_round_pos_" + pos, key, "draft_rounds")
                ratio("per_draft_pos_" + pos, key, "drafted_pos_" + pos)
            elif engine == "ninfer":
                ratio("per_attempt_pos_" + pos, key, "attempted_pos_" + pos)


@dataclass
class _Window:
    """Retain endpoints and extrema only. Reject counters after any visible reset."""

    first: Numbers | None = None
    last: Numbers = field(default_factory=dict)
    gauges: Numbers = field(default_factory=dict)
    previous: Numbers = field(default_factory=dict)
    samples: int = 0
    reset: bool = False
    identity: str | float | None = None
    restarted: bool = False

    def observe(self, sample: Numbers, identity: str | float | None = None):
        if identity:
            self.restarted |= bool(self.identity and identity != self.identity)
            self.identity = identity
        if self.first is None:
            self.first = sample
        for k, v in sample.items():
            if k.endswith("_max"):
                self.gauges[k] = max(v, self.gauges.get(k, v))
            elif k.endswith("_min"):
                self.gauges[k] = min(v, self.gauges.get(k, v))
            elif k.endswith("_last"):
                self.gauges[k] = v
            else:
                self.reset |= v < self.previous.get(k, v)
                self.previous[k] = v
        self.last = sample
        self.samples += bool(sample)

    def totals(self) -> Numbers:
        if self.reset or self.restarted or not self.first:
            return self.gauges.copy()
        return self.gauges | {
            k: v - self.first[k]
            for k, v in self.last.items()
            if k in self.first and k not in self.gauges and v >= self.first[k]
        }


async def _scrape(
    http: httpx.AsyncClient, p: Profile, series: dict[str, str | None]
) -> tuple[str, Numbers]:
    if p.engine not in ENDPOINTS:
        return "unsupported", {}
    url = p.url.removesuffix("/v1") + ENDPOINTS[p.engine]
    try:
        async with (
            asyncio.timeout(2),
            http.stream(
                "GET", url, headers={"Accept-Encoding": "identity"}, follow_redirects=False
            ) as response,
        ):
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                return "unavailable", {}
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > LIMIT:
                    return "oversized", {}
                body.extend(chunk)
        if p.engine == "hibana":
            numbers = await asyncio.to_thread(_hibana, bytes(body))
        else:
            numbers = await asyncio.to_thread(_prom, p.engine, bytes(body), series)
        return ("ok" if numbers.keys() - {"start_time"} else "unavailable"), numbers
    except (TimeoutError, httpx.TransportError):
        return "unreachable", {}
    except (ValueError, RecursionError, httpx.HTTPError):
        return "invalid", {}


def _read(path: Path) -> str:
    try:
        return path.read_text()
    except (OSError, UnicodeError):
        return ""


def _fields(path: Path) -> dict[str, int]:
    return {k: int(v) for k, v in re.findall(r"^([\w]+):?\s+(\d+)", _read(path), re.MULTILINE)}


def _host() -> Numbers:
    mem = _fields(PROC / "meminfo")
    vm = _fields(PROC / "vmstat")
    data: Numbers = {k: vm[k] for k in ("pgmajfault", "pswpin", "pswpout", "oom_kill") if k in vm}
    if "MemAvailable" in mem:
        data["available_kib_min"] = mem["MemAvailable"]
    if "SwapFree" in mem and "SwapTotal" in mem:
        data["swap_used_kib_max"] = mem["SwapTotal"] - mem["SwapFree"]
    for resource in ("memory", "io"):
        psi = _read(PROC / "pressure" / resource)
        for stall, total in re.findall(r"^(some|full) .*total=(\d+)", psi, re.MULTILINE):
            data[f"{resource}_psi_{stall}_us"] = int(total)
    for line in _read(PROC / "diskstats").splitlines():
        row = line.split()
        if len(row) >= 10 and re.fullmatch(r"nvme\d+n\d+|[sv]d[a-z]+|mmcblk\d+", row[2]):
            for action, index in (("read", 5), ("write", 9)):
                key = "disk_" + action + "_bytes"
                data[key] = data.get(key, 0) + int(row[index]) * 512
    return data


def _service(unit: str) -> tuple[Numbers, str | None]:
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]{0,254}", unit):
        return {}, None
    try:
        raw = subprocess.check_output(
            [
                "systemctl",
                "--user",
                "show",
                "--property=InvocationID,ActiveState,ControlGroup,Result,MemoryPeak",
                "--",
                unit,
            ],
            text=True,
            timeout=1,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}, None
    info = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    data: Numbers = {}
    if info.get("ActiveState"):
        data["inactive_max"] = int(info["ActiveState"] != "active")
    if info.get("Result"):
        data["oom_result_max"] = int(info["Result"] == "oom-kill")
    peak = info.get("MemoryPeak", "")
    if peak.isdecimal() and int(peak) < 2**63:
        data["lifetime_peak_bytes_max"] = int(peak)
    path = info.get("ControlGroup", "")
    if path.startswith("/") and path != "/" and ".." not in Path(path).parts:
        group = CGROUP / path.lstrip("/")
        events = _fields(group / "memory.events")
        data.update({k: events[k] for k in ("oom", "oom_kill") if k in events})
        for name, key in (
            ("memory.current", "sampled_bytes_max"),
            ("memory.peak", "lifetime_peak_bytes_max"),
            ("memory.swap.current", "swap_bytes_max"),
        ):
            value = _read(group / name).strip()
            if value.isdecimal():
                data[key] = int(value)
    return data, info.get("InvocationID")


# Periodic logs are a separate observation scope. Keep sample maxima, latest
# rounded interval values and sums only for fields printed as interval counts.
LOG_FIELDS = {
    "vllm": {
        "Avg prompt throughput": "prompt_tps_last",
        "Avg generation throughput": "generation_tps_last",
        "Running": "running_max",
        "Waiting": "waiting_max",
        "GPU KV cache usage": "kv_pct_max",
        "Prefix cache hit rate": "prefix_hit_pct_last",
        "Mean acceptance length": "mean_acceptance_length_last",
        "Accepted": "accepted",
        "Drafted": "drafted",
        "Verified": "verified",
        "Avg Draft acceptance rate": "draft_accept_pct_last",
    },
    "sglang": {
        "#running-req": "running_max",
        "#queue-req": "queued_max",
        "#new-token": "new_tokens",
        "#cached-token": "cached_tokens",
        "accept len": "accept_length_last",
        "accept rate": "accept_rate_last",
        "gen throughput (token/s)": "generation_tps_last",
        "input throughput (token/s)": "input_tps_last",
        "full token usage": "full_token_usage_max",
        "mamba usage": "mamba_usage_max",
    },
}


def _cursor(log: Path):
    try:
        info = log.stat()
        if stat.S_ISREG(info.st_mode):
            return info.st_dev, info.st_ino, info.st_size
    except OSError:
        pass
    return None


def _log(log: Path, cursor, end, engine: str) -> dict[str, Value]:
    if engine not in LOG_FIELDS:
        return {"status": "unsupported"}
    if not cursor or not end:
        return {"status": "unavailable"}
    size = end[2] - cursor[2]
    if end[:2] != cursor[:2] or size < 0:
        return {"status": "rotated"}
    if size > LIMIT:
        return {"status": "oversized"}
    try:
        with open(
            log, "rb", opener=lambda path, flags: os.open(path, flags | os.O_NONBLOCK)
        ) as stream:
            info = os.fstat(stream.fileno())
            if (info.st_dev, info.st_ino) != cursor[:2] or info.st_size < end[2]:
                return {"status": "rotated"}
            stream.seek(cursor[2])
            raw = stream.read(size)
    except OSError:
        return {"status": "unavailable"}
    data: Numbers = {}
    starts = (
        ("SpecDecoding metrics: ", "Avg prompt throughput: ")
        if engine == "vllm"
        else ("Decode batch, ", "Prefill batch, ")
    )
    for line in raw.decode(errors="replace").split("\n")[:-1]:
        if not any(start in line for start in starts):
            continue
        found = False
        for label, key in LOG_FIELDS[engine].items():
            match = re.search(re.escape(label) + r": (\d{1,15}(?:\.\d+)?)\b", line)
            if match:
                found = True
                value = float(match[1])
                if key.endswith("_max"):
                    value = max(value, data.get(key, value))
                elif not key.endswith("_last"):
                    value += data.get(key, 0)
                data[key] = value
        if found:
            data["lines"] = data.get("lines", 0) + 1
        if engine == "vllm" and (
            match := re.search("Per-position acceptance rate: ([0-9., ]+)", line)
        ):
            for pos, part in enumerate(match[1].split(",")[:100]):
                if re.fullmatch(r"[01]\.\d+", part.strip()):
                    data[f"per_draft_pos_{pos}_last"] = float(part)
    return {"status": "ok" if data else "no_samples", **data}


@asynccontextmanager
async def monitor(
    run: Run,
    http: httpx.AsyncClient,
    p: Profile,
    service: str | None = None,
    log: Path | None = None,
):
    engine, host, unit = _Window(), _Window(), _Window()
    result = run.machine
    result.update(telemetry_version=1, engine_status="pending")
    result["sensor_version"] = 1
    sensor = _Window()
    done = asyncio.Event()
    started = time.time()

    async def sample_sensors():
        sensor.observe(sensors.extrema(await asyncio.to_thread(sensors.sample)))

    series: dict[str, str | None] = {}

    async def remote():
        status, sample = await _scrape(http, p, series)
        if status == "unreachable":
            result["engine_unreachable"] = True
        if status != "ok" or result["engine_status"] == "pending":
            result["engine_status"] = status
        identity = sample.pop("start_time", None)
        engine.observe(sample, identity)

    async def local():
        host.observe(await asyncio.to_thread(_host))
        if service:
            data, invocation = await asyncio.to_thread(_service, service)
            if not data:
                result["service_unavailable"] = True
            unit.observe(data, invocation)

    async def repeat(seconds, sample):
        while not done.is_set():
            try:
                await asyncio.wait_for(done.wait(), seconds)
            except TimeoutError:
                await sample()

    await asyncio.gather(remote(), local(), sample_sensors())
    cursor = _cursor(log) if log else None
    tasks = [asyncio.create_task(repeat(1, local)), asyncio.create_task(repeat(5, remote))]
    tasks.append(asyncio.create_task(repeat(2, sample_sensors)))
    try:
        yield
    finally:
        ended = time.time()
        done.set()
        end = _cursor(log) if log else None
        await asyncio.gather(*tasks)
        await asyncio.gather(remote(), local(), sample_sensors())
        if service:
            result.update(await asyncio.to_thread(sensors.pacing, service, started, ended))
        for name, window in (
            ("sensor", sensor),
            ("engine", engine),
            ("host", host),
            ("service", unit),
        ):
            if name == "service" and not service:
                continue
            if window.restarted:
                result[name + "_restarted"] = True
            if window.reset:
                result[name + "_counter_reset"] = True
            totals = window.totals()
            if name == "engine":
                if unit.restarted:
                    totals = window.gauges.copy()
                for key, identity in series.items():
                    if identity is None:
                        totals.pop(key, None)
                _rates(p.engine, totals)
            if name == "service" and "inactive_max" in totals:
                result["service_inactive"] = bool(totals.pop("inactive_max"))
            result[name + "_samples"] = window.samples
            result.update({name + "_" + k: v for k, v in totals.items()})
        for stage, sample in (("before", host.first), ("after", host.last)):
            if sample and "available_kib_min" in sample:
                result["host_available_kib_" + stage] = sample["available_kib_min"]
        if None in series.values():
            result["engine_ambiguous_series"] = True
        if log:
            fields = await asyncio.to_thread(_log, log, cursor, end, p.engine)
            result.update({"log_" + k: v for k, v in fields.items()})


def summary(r: Run) -> str:
    if r.machine.get("telemetry_version") != 1:
        return ""
    rows = [
        "## Telemetry",
        "",
        (
            "Whole-run observations, including any warmup and other clients. "
            "Missing values are unavailable. Local host and service samples can miss brief peaks."
        ),
        "",
        "| Source | Observations |",
        "|---|---|",
    ]
    if r.machine.get("service_pacing_notices"):
        rows[2:2] = [
            f"**Engine paced GPU work due to heat.** {r.machine['service_pacing_notices']} log notices. These timings include pacing.",
            "",
        ]
    if any(k.endswith("_thermal_slowdown_max") and v for k, v in r.machine.items()):
        rows[2:2] = ["**NVIDIA reported thermal slowdown during sampling.**", ""]
    for name, label in [
        ("engine", f"{r.engine} snapshots"),
        ("log", "Appended log intervals"),
        ("host", "Evaluator host"),
        ("sensor", "Local thermals and clocks"),
        ("service", "Local user service"),
    ]:
        fields = []
        for key, value in sorted(r.machine.items()):
            if not key.startswith(name + "_") or value is None:
                continue
            shown = f"{value:.5g}" if isinstance(value, float) else str(value)
            fields.append(key.removeprefix(name + "_").replace("_", " ") + " " + shown)
        for i in range(0, len(fields), 4):
            rows.append(
                "| " + (label if i == 0 else "") + " | " + " · ".join(fields[i : i + 4]) + " |"
            )
    return "\n".join(rows)
