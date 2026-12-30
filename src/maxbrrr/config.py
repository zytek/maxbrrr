"""Read-only, allowlisted endpoint discovery. Credentials are environment-only."""

import hashlib
import json
import os
import re
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field, field_validator, model_validator

from . import inventory
from . import openrouter as router
from .domain import Label, Record, Value, digest, safe_alias
from .transport import transport

CRITICAL = ("build", "weights", "context", "cache", "speculation", "reasoning", "sampling")


class Profile(Record):
    engine: Literal[
        "vllm",
        "ninfer",
        "hibana",
        "sglang",
        "spark-cu",
        "generic",
        "infernix",
        "veloengine",
        "ds4",
        "openrouter",
    ] = "generic"
    openrouter: router.Route | None = None
    quantization: Label | None = None
    url: str
    model: str
    context: int | None = Field(default=None, ge=512)
    build: Label | None = None
    weights: Label | None = None
    cache: Label | None = None
    speculation: Label | None = None
    card: Label | None = None
    review: Label | None = None
    adapter: Label = "off"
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

    @model_validator(mode="after")
    def check_route(self):
        if self.engine == "openrouter":
            if not self.openrouter or self.url != router.BASE or self.review or self.quantization:
                raise ValueError("invalid OpenRouter profile")
            router.public_path(self.model, range(2, 3))
        elif self.openrouter or urlsplit(self.url).hostname == "openrouter.ai":
            raise ValueError("use a pinned OpenRouter profile")
        return self

    def api_key(self) -> str | None:
        return router.key(self.url) if self.openrouter else os.environ.get("MAXBRRR_API_KEY")

    @field_validator(
        "quantization", "review", "adapter", "build", "weights", "cache", "speculation", "card"
    )
    @classmethod
    def public_label(cls, value):
        if value is not None and safe_alias(value) != value:
            raise ValueError("invalid public label")
        return value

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


def profile_client(timeout: float, p: Profile) -> httpx.AsyncClient:
    if p.openrouter:
        return httpx.AsyncClient(timeout=timeout, transport=transport(), trust_env=False)
    return client(timeout)


def client(timeout: float) -> httpx.AsyncClient:
    key = os.environ.get("MAXBRRR_API_KEY")
    return httpx.AsyncClient(
        timeout=timeout,
        transport=transport(),
        trust_env=False,
        headers={"Authorization": "Bearer " + key} if key else {},
    )


def runtime_fields(engine: str, info: dict) -> dict[str, Value]:
    """Project only stable, typed fields. Both endpoints include private paths."""
    out: dict[str, Value] = {}

    def child(data, key):
        value = data.get(key)
        return value if isinstance(value, dict) else {}

    def copy(data, *keys, kind=str):
        for key in keys:
            value = data.get(key)
            if type(value) is kind and (kind is not int or value >= 0):
                out["runtime_" + key.replace(".", "_")] = (
                    safe_alias(value) if kind is str else value
                )

    if engine == "ninfer":
        model = child(info, "model")
        copy(model, "kv_cache", "swa_kv_cache", "linear_state_dtype")
        copy(model, "max_concurrency", "prefill_chunk", "context_token_capacity_estimate", kind=int)
        limit = model.get("max_context")
        if type(limit) is int and limit > 0:
            out["runtime_context"] = limit
        config = child(info, "configuration")
        # These are server defaults. A client may supply per-request overrides.
        copy(config, "generation.sampling.top_k", "generation.sampling.seed", kind=int)
        for key in ("temperature", "top_p", "min_p", "presence_penalty", "frequency_penalty"):
            value = config.get("generation.sampling." + key)
            if type(value) in (float, int) and -1e9 < value < 1e9:
                out["runtime_generation_sampling_" + key] = value
        copy(config, "speculative.backend", "speculative.proposal_head")
        copy(config, "speculative.draft_tokens", kind=int)
        copy(config, "context_cache.prefix_reuse", kind=bool)
        if config.get("speculative.backend") == "none":
            out["speculation"] = "off"
    elif engine == "hibana":
        revision = info.get("revision")
        if isinstance(revision, str) and re.fullmatch("[0-9a-f]{40,64}", revision):
            out["weights"] = revision
        copy(info, "kv_cache_dtype", "mamba_ssm_dtype", "attention_backend", "gdn_backend")
        copy(
            info,
            "max_running_requests",
            "tp_size",
            "kv_pages",
            "state_slots",
            "chunked_prefill_size",
            kind=int,
        )
        config = child(info, "config")
        copy(config, "profile")
        copy(config, "w3_decode", kind=bool)
        if info.get("w3_target_identity") is not None:
            out["runtime_w3_digest"] = digest(info["w3_target_identity"])
        if "w3_warning" in info:
            out["runtime_w3_warning"] = bool(info["w3_warning"])
        if "speculative" in info and info["speculative"] is None:
            out["speculation"] = "off"
        spec = child(info, "speculative")
        copy(spec, "algorithm", "draft_precision")
        copy(spec, "num_draft_tokens", kind=int)
        accept = child(spec, "accept_default")
        copy(accept, "accept_top_k", kind=int)
        copy(accept, "accept_soft", kind=bool)
        margin = accept.get("accept_margin")
        if type(margin) in (float, int) and 0 <= margin < 1e9:
            out["runtime_accept_margin"] = margin
    return out


async def discover(http: httpx.AsyncClient, p: Profile) -> dict[str, Value]:
    """Resolve the selected alias and allowlisted runtime observations."""
    if p.openrouter:
        return await router.discover(http, p.model, p.openrouter)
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
        result.update(runtime_fields(p.engine, info))
        for key in ("version", "git_commit", "commit"):
            if isinstance(info.get(key), str):
                result["runtime_" + key] = safe_alias(info[key])
        for key in ("max_model_len", "context_length", "max_context_len"):
            if type(info.get(key)) is int and info[key] > 0:
                result["runtime_context"] = info[key]
                break
        if "runtime_context" in result:
            result.setdefault("context", result["runtime_context"])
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
    if p.quantization:
        data["quantization"] = p.quantization
    if p.openrouter:
        data.update(
            routing="openrouter-v1",
            remote_model=p.model,
            provider_tag=p.openrouter.tag,
            quantization=p.openrouter.quantization,
            allow_fallbacks=False,
            require_parameters=True,
            data_collection="deny",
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
    for key in (*CRITICAL, "quantization"):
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
        for k in (*CRITICAL, "quantization")
        if intended.get(k) is not None
        and evidence.get(k) is not None
        and (intended.get("mapped_effort", intended[k]) if k == "reasoning" else intended[k])
        != evidence[k]
    ]
    if evidence.get("runtime_context", evidence.get("context")) != evidence.get("context"):
        result.append("runtime_context")
    if evidence.get("runtime_w3_warning"):
        result.append("w3_fallback")
    reuse = evidence.get("runtime_context_cache_prefix_reuse")
    backend = str(
        evidence.get("runtime_speculative_backend")
        or evidence.get("runtime_algorithm")
        or "unknown"
    ).lower()
    for source in (intended, evidence):
        cache = str(source.get("cache")).lower()
        speculation = str(source.get("speculation", "")).lower()
        if type(reuse) is bool and cache == ("off" if reuse else "on") and "cache" not in result:
            result.append("cache")
        if backend != "unknown" and "speculation" not in result:
            enabled = backend not in ("none", "off")
            if speculation == ("off" if enabled else "on") or (
                speculation in ("mtp", "dflash", "dflash2", "dspark") and speculation != backend
            ):
                result.append("speculation")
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


def machine() -> dict[str, Value]:
    return inventory.machine()
