"""Read-only, allowlisted endpoint discovery. Credentials are environment-only."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field, field_validator

from .domain import Label, Record, Value, digest, safe_alias
from .transport import transport

CRITICAL = ("build", "weights", "context", "cache", "speculation", "reasoning", "sampling")


class Profile(Record):
    engine: Literal["vllm", "ninfer", "hibana", "sglang", "generic"] = "generic"
    url: str
    model: str
    context: int | None = Field(default=None, ge=512)
    build: Label | None = None
    weights: Label | None = None
    cache: Label | None = None
    speculation: Label | None = None
    card: Label | None = None
    policy: Literal["recommended", "custom"] = "custom"
    reasoning: Literal["template", "off", "low", "medium", "high", "xhigh"] = "medium"
    sampling: dict[
        Literal[
            "temperature",
            "top_p",
            "top_k",
            "min_p",
            "presence_penalty",
            "frequency_penalty",
            "seed",
        ],
        float | int,
    ] = Field(default_factory=dict)

    # Runtime evidence is supplied separately and never inferred from declarations.
    @field_validator("url")
    @classmethod
    def validate_url(cls, v):
        parts = urlsplit(v)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
        ):
            raise ValueError("use a plain API base URL")
        return v.rstrip("/")


def load_profile(
    root: Path, name: str | None, url: str | None, model: str | None
) -> tuple[str, Profile]:
    if name:
        if url or safe_alias(name) != name:
            raise ValueError("invalid profile selection")
        raw = tomllib.loads((root / "profiles" / f"{name}.toml").read_text())
        if model:
            raw["model"] = model
        return name, Profile.model_validate(raw)
    if not url or not model:
        raise ValueError("use --profile or both --url and --model")
    return "adhoc", Profile(url=url, model=model)


def client(timeout: float) -> httpx.AsyncClient:
    key = os.environ.get("SPARK_EVAL_API_KEY")
    return httpx.AsyncClient(
        timeout=timeout,
        transport=transport(),
        trust_env=False,
        headers={"Authorization": "Bearer " + key} if key else {},
    )


async def discover(http: httpx.AsyncClient, p: Profile) -> dict[str, Value]:
    """Only copy numeric capacity, known build identifier and selected alias."""
    result: dict[str, Value] = {}

    async def get(url):
        try:
            r = await http.get(url, timeout=5)
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict):
                    return data
        except httpx.HTTPError:
            if url == p.url + "/models":
                raise ValueError("model discovery unreachable") from None
        except ValueError:
            pass
        return {}

    data = await get(p.url + "/models")
    if "data" in data and not isinstance(data["data"], list):
        raise ValueError("empty model listing")
    models = {
        m["id"]: m
        for m in data.get("data") or []
        if isinstance(m, dict) and isinstance(m.get("id"), str)
    }
    if p.model == "auto":
        if len(models) != 1:
            raise ValueError("auto requires one advertised model")
        p.model = next(iter(models))
    if models:
        if p.model not in models:
            raise ValueError("model mismatch")
        result["model"] = safe_alias(p.model)
    elif data:
        raise ValueError("empty model listing")
    row = models.get(p.model, {})
    limit = row.get("max_model_len")
    if type(limit) is int and limit > 0:
        result["context"] = limit
    path = {"vllm": "/version", "ninfer": "/monitor/info", "hibana": "/get_server_info"}.get(
        p.engine
    )
    if path:
        info = await get(p.url.removesuffix("/v1") + path)
        result["runtime_info"] = bool(info)
        for key in ("version", "git_commit", "commit"):
            if isinstance(info.get(key), str):
                result["runtime_" + key] = safe_alias(info[key])
        for key in ("max_model_len", "context_length", "max_context_len"):
            if type(info.get(key)) is int and info[key] > 0:
                result["runtime_context"] = info[key]
                if "context" not in result:
                    result["context"] = info[key]
                break
    return result


def settings(p: Profile, speed: bool, timeout: float) -> dict[str, Value]:
    data: dict[str, Value] = {
        k: getattr(p, k) for k in ("context", "build", "weights", "cache", "speculation", "card")
    }
    data.update(
        reasoning="off" if speed else p.reasoning,
        sampling="greedy" if speed else (p.policy if p.sampling else "provider-default"),
        timeout_s=timeout,
        concurrency=1,
    )
    if speed:
        data["temperature"] = 0
    else:
        for key, value in p.sampling.items():
            data[key] = value
    return data


def attest(path: Path, p: Profile, observed: dict[str, Value]) -> None:
    """Bind the operator's normalized runtime snapshot to this endpoint and discovery."""
    wrapper = tomllib.loads(path.read_text())
    source = (path.parent / wrapper["source"]).read_bytes()
    sha = hashlib.sha256(source).hexdigest()
    if sha != wrapper.get("source_sha256"):
        raise ValueError("runtime evidence changed")
    raw = json.loads(source)
    if (
        not isinstance(raw, dict)
        or raw.get("model") != p.model
        or raw.get("engine") != p.engine
        or raw.get("url") != p.url
    ):
        raise ValueError("runtime evidence identity mismatch")
    stamp = raw.get("captured_at")
    if type(stamp) not in (int, float) or not 0 <= time.time() - stamp <= 900:
        raise ValueError("runtime evidence expired")
    if observed.get("model") != safe_alias(p.model):
        raise ValueError("runtime evidence identity mismatch")
    for field in ("version", "git_commit", "commit"):
        live = observed.get("runtime_" + field)
        if live and raw.get(field) != live:
            raise ValueError("conflicting runtime evidence")
    observed["operator_source"] = sha
    observed["operator_captured_at"] = stamp
    for key in CRITICAL:
        value = raw.get(key)
        if value is None:
            continue
        if key == "context":
            if type(value) is not int or value <= 0:
                raise ValueError("bad context")
        elif not isinstance(value, str) or safe_alias(value) != value:
            raise ValueError("bad evidence label")
        if key in observed and observed[key] != value:
            raise ValueError("conflicting runtime evidence")
        if key == "build" and any(
            observed.get(k) and not str(value).startswith(str(observed[k]))
            for k in ("runtime_git_commit", "runtime_commit")
        ):
            raise ValueError("conflicting runtime evidence")
        observed["operator_" + key] = value
        observed.setdefault(key, value)


def conflicts(p: Profile, intended: dict, evidence: dict) -> list[str]:
    result = [
        k
        for k in CRITICAL
        if intended.get(k) is not None
        and evidence.get(k) is not None
        and (intended.get("mapped_effort", intended[k]) if k == "reasoning" else intended[k])
        != evidence[k]
    ]
    if evidence.get("runtime_context", evidence.get("context")) != evidence.get("context"):
        result.append("runtime_context")
    return result


def revision() -> str:
    try:
        root = Path(__file__).parent

        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, text=True, timeout=3
            ).strip()

        return git("rev-parse", "HEAD") + (
            "-dirty" if git("status", "--porcelain", "--", ".") else ""
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def machine() -> dict[str, Value]:
    info: dict[str, Value] = {
        "arch": platform.machine(),
        "kernel": platform.release(),
        "host_id": digest(platform.node())[:12],
    }
    if shutil.which("nvidia-smi"):
        fields = "driver_version,temperature.gpu,utilization.gpu,memory.free,power.draw,clocks.sm"
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
            )
            for k, v in zip(fields.split(","), out.splitlines()[0].split(","), strict=True):
                if v.strip().replace(".", "").isdigit():
                    info[k] = v.strip()
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
    return info


def pi_version() -> str:
    try:
        version = subprocess.check_output(
            ["/usr/bin/pi", "--version"],
            timeout=5,
            stderr=subprocess.DEVNULL,
            text=True,
            env={"HOME": "/nonexistent", "PATH": "/usr/bin"},
        ).strip()
        return safe_alias(version)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
