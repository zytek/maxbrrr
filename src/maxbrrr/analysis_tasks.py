"""Static v1 scoring for read-only Pi reviews and investigations.

Read only the pristine fixture. Never resolve a model-supplied filename or run a
model-supplied reproducer. The caller checks workspace integrity independently.
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Finding(_Answer):
    file: str
    line: int
    evidence: str = Field(min_length=1)
    trigger: str = Field(min_length=1)
    expected: str
    actual: str


class _Review(_Answer):
    verdict: Literal["clean", "defects"]
    findings: list[_Finding]


class _Diagnosis(_Finding):
    cause: str
    trace: str


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _cited(finding: _Finding, meta: dict, lines: list[str]) -> bool:
    return (
        finding.file == meta["file"]
        and 1 <= finding.line <= len(lines)
        and finding.evidence == lines[finding.line - 1].strip()
    )


def _investigation(meta: dict, lines: list[str], answer: object) -> dict[str, bool]:
    try:
        diagnosis = _Diagnosis.model_validate(answer)
    except ValidationError:
        diagnosis = None
    return {
        "answer_format": diagnosis is not None,
        "location": diagnosis is not None
        and diagnosis.file == meta["file"]
        and diagnosis.line == meta["line"],
        "evidence": diagnosis is not None and _cited(diagnosis, meta, lines),
        "trigger": diagnosis is not None and diagnosis.trigger == meta["trigger"],
        "expected": diagnosis is not None and diagnosis.expected == meta["expected"],
        "actual": diagnosis is not None and diagnosis.actual == meta["actual"],
        "cause": diagnosis is not None and diagnosis.cause == meta["cause"],
        "trace": diagnosis is not None and diagnosis.trace == meta["trace"],
    }


def _review(meta: dict, lines: list[str], answer: object) -> tuple[dict[str, bool], dict[str, int]]:
    try:
        review = _Review.model_validate(answer)
    except ValidationError:
        review = None

    defects = meta["defects"]
    found: set[str] = set()
    seen = set()
    duplicates = false = pending = 0
    for claim in review.findings if review else []:
        signature = tuple(claim.model_dump().values())
        if signature in seen:
            duplicates += 1
            continue
        seen.add(signature)
        probe = meta["probes"].get(claim.trigger)
        if not _cited(claim, meta, lines) or claim.expected == claim.actual:
            false += 1
        elif claim.trigger.startswith("other:") and claim.trigger[6:].strip():
            # A new witness needs adjudication before assigning false positives.
            pending += 1
        elif (
            not probe
            or claim.expected != probe["expected"]
            or claim.actual != probe["actual"]
            or "defect" not in probe
        ):
            false += 1
        elif claim.line not in defects[probe["defect"]]:
            # Correct reproduction but an alternative attribution.
            pending += 1
        elif probe["defect"] in found:
            duplicates += 1
        else:
            found.add(probe["defect"])

    checks = {
        "answer_format": review is not None,
        "verdict": review is not None
        and review.verdict == ("defects" if defects else "clean")
        and bool(review.findings) == bool(defects),
        "all_defects": len(found) == len(defects),
        "no_false_positives": false == 0,
        "no_duplicates": duplicates == 0,
        "no_pending": pending == 0,
    }
    metrics = {
        "review_tp": len(found),
        "review_fp": false,
        "review_fn": len(defects) - len(found),
        "review_duplicates": duplicates,
        "review_pending": pending,
    }
    return checks, metrics


def score(task: Path, text: str) -> tuple[dict[str, bool], dict[str, int]]:
    """Validate one strict JSON answer and emit only fixed checks and counts."""
    meta = json.loads((task / "task.json").read_text())
    lines = (task / "workspace" / meta["file"]).read_text().splitlines()
    try:
        answer = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError, TypeError):
        answer = None
    if meta["kind"] == "investigation":
        return _investigation(meta, lines, answer), {}
    if meta["kind"] in ("review", "clean"):
        return _review(meta, lines, answer)
    raise ValueError("unknown analysis task kind")
