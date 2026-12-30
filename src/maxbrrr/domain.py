"""Portable records. Raw endpoint replies and local paths never enter these types."""

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Existing two-width diagnostics retain their original contract.
WIDTH_LIMITS = {
    "width-study": (1, 2),
    "width-panel": (1, 2, 4),
    "width-holdout": (1, 2, 4),
    "width-repository": (1, 2),
    "width-app": (1, 2),
}
WIDTH_PROTOCOLS = tuple(f"{name}-v1" for name in WIDTH_LIMITS)

Label = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,127}$")]
Value = str | int | float | bool | None
Metrics = dict[str, int | float | None]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def utc() -> str:
    return datetime.now(UTC).isoformat()


def identifier() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12]


def safe_alias(value: str) -> str:
    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,95}", value) and not value.lower().startswith(
        ("sk-", "hf_", "ghp_", "github_pat_", "glpat-")
    ):
        return value
    return "id-" + digest(value)[:16]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Attempt(Record):
    case: Label
    trial: int = 1
    fixture: str = ""
    request_hash: str | None = None
    status: Literal["pending", "running", "pass", "fail", "error", "interrupted"] = "pending"
    error: Label | None = None
    target: int | None = None
    cap: int | None = None
    cache: Literal["fresh", "reuse", "resume"] | None = None
    finish: Label | None = None
    metrics: Metrics = Field(default_factory=dict)
    checks: dict[Label, bool] = Field(default_factory=dict)
    answer_hash: str | None = None
    family: Label | None = None
    outcomes: dict[Label, Label] = Field(default_factory=dict)
    flags: list[Label] = Field(default_factory=list)

    @property
    def key(self):
        return f"{self.case}.{self.trial}"


class Run(Record):
    version: Literal[1] = 1
    id: Label = Field(default_factory=identifier)
    created: str = Field(default_factory=utc)
    ended: str | None = None
    profile: Label
    engine: Label
    model: Label
    protocol: Label
    evaluator: str
    settings: dict[str, Value]
    evidence: dict[str, Value] = Field(default_factory=dict)
    conflicts: list[str] = Field(default_factory=list)
    machine: dict[str, Value] = Field(default_factory=dict)
    attempts: list[Attempt]
    warmup: Attempt | None = None
    duration_s: float | None = None
    interrupted: bool = False
    change: Label | None = None
    parent: Label | None = None
