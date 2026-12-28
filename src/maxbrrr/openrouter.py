"""Pinned hosted comparisons. The catalog describes a route, never attests a launch."""

import os
from dataclasses import dataclass
from math import isfinite
from typing import Literal

import httpx
from pydantic import field_validator

from .domain import Label, Metrics, Record, Value, safe_alias

BASE = "https://openrouter.ai/api/v1"


class RouteError(ValueError):
    """Fixed local diagnostics safe to show to the operator."""


def public_path(path: str, parts: range) -> str:
    segments = path.split("/")
    if len(segments) not in parts or any(safe_alias(s) != s for s in segments):
        raise ValueError("invalid catalog identifier")
    return path


class Route(Record):
    tag: str
    provider: Label
    canonical: str
    quantization: Literal["bf16", "fp16", "fp32", "fp8", "fp4", "int8", "int4", "unknown"]

    @field_validator("tag", "canonical", "provider")
    @classmethod
    def public(cls, value, info):
        return public_path(
            value,
            {"tag": range(1, 5), "canonical": range(2, 3), "provider": range(1, 2)}[
                info.field_name
            ],
        )

    def payload(self, body: dict) -> dict:
        data = body.copy()
        data.pop("stream_options", None)  # Usage is automatic on OpenRouter.
        template = data.pop("chat_template_kwargs")
        level = data.pop("reasoning_effort", template.get("reasoning_effort"))
        if not template["enable_thinking"]:
            level = "none"
        if level:
            data["reasoning"] = {"effort": level}
        data["provider"] = {
            "only": [self.tag],
            "allow_fallbacks": False,
            "require_parameters": True,
            "quantizations": [self.quantization],
            "data_collection": "deny",
        }
        return data


def key(url: str) -> str:
    if url != BASE:
        raise RouteError("OpenRouter requires the official HTTPS base URL.")
    token = os.environ.get("OPENROUTER_API_KEY")
    if not token:
        raise RouteError("Set OPENROUTER_API_KEY for generation with a budgeted key.")
    return token


async def discover(http: httpx.AsyncClient, model: str, route: Route) -> dict[str, Value]:
    async def get(path: str):
        response = await http.get(BASE + path, timeout=15)
        response.raise_for_status()
        return response.json()["data"]

    try:
        models = await get("/models")
        (row,) = [m for m in models if m["id"] == model]
        if row["canonical_slug"] != route.canonical:
            raise ValueError
        reasoning = row.get("reasoning") or {}
        efforts = reasoning.get("supported_efforts")
        if isinstance(efforts, list):
            allowed = [
                x
                for x in ("none", "minimal", "low", "medium", "high", "xhigh", "max")
                if x in efforts
            ]
            if reasoning.get("mandatory") and "none" in allowed:
                allowed.remove("none")
        else:
            allowed = None
        data = await get(f"/models/{model}/endpoints")
        if data["id"] != model:
            raise ValueError
        (endpoint,) = [
            e
            for e in data["endpoints"]
            if e.get("tag") == route.tag
            and e.get("quantization") == route.quantization
            and e.get("provider_name") == route.provider
            and e.get("model_id") == model
        ]
        context = endpoint["context_length"]
        if type(context) is not int or context < 512:
            raise ValueError
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise RouteError(
            "OpenRouter catalog unavailable or model, provider or precision changed. Check the pinned route."
        ) from None
    return {
        "model": safe_alias(model),
        "catalog_model": route.canonical,
        "catalog_provider": route.provider,
        "catalog_tag": route.tag,
        "catalog_quantization": route.quantization,
        "catalog_context": context,
        "catalog_efforts": ",".join(allowed) if allowed is not None else None,
        "context": context,
        "verified_precision": None,
    }


@dataclass
class Receipt:
    """One stream. Never retain arbitrary provider strings or generation IDs."""

    route: Route
    provider_seen: bool = False
    model_seen: bool = False
    cost: float | None = None

    def observe(self, event: dict, model: str) -> str | None:
        if event.get("provider") is not None:
            if event["provider"] != self.route.provider:
                return "provider_mismatch"
            self.provider_seen = True
        if event.get("model") is not None:
            if event["model"] not in (model, self.route.canonical):
                return "model_mismatch"
            self.model_seen = True
        usage = event.get("usage")
        if isinstance(usage, dict) and (cost := usage.get("cost")) is not None:
            if type(cost) not in (int, float) or not 0 <= cost < 1e12 or not isfinite(cost):
                return "invalid_usage"
            self.cost = cost
        return None


def accounting(receipts: list[Receipt]) -> Metrics:
    costs = [r.cost for r in receipts if r.cost is not None]
    return {
        "openrouter_requests": len(receipts),
        "openrouter_provider_matches": sum(r.provider_seen for r in receipts),
        "openrouter_model_matches": sum(r.model_seen for r in receipts),
        "openrouter_cost_reports": len(costs),
        "openrouter_cost_credits": sum(costs) if costs and len(costs) == len(receipts) else None,
    }
