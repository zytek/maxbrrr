"""Read December's compact record-dec.py reports. Never load or execute source scripts."""

import hashlib
import json
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeFloat, NonNegativeInt, PositiveInt

from . import history
from .domain import Attempt, Run, Value, digest, safe_alias

PROTOCOL = "legacy-dec-v1"
CASES = {
    "coding": ("merge", "window", "deps", "cache", "cold-window", "reuse-deps", "reuse2-cache"),
    "repair": ("pages", "chunks", "settings", "paths"),
    "context": ("context", "context-reuse"),
}
LAUNCHERS = {
    "./serve-dec.sh": "vllm",
    "./serve-ornith.sh": "vllm",
    "./serve-qwen-pi.sh": "vllm",
    "./serve-sgl-dec.sh": "sglang",
}


class _Row(BaseModel):
    # No free-form fields except the model alias and the task (checked against CASES).
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    task: str
    model: str
    passed: bool
    prompt: NonNegativeInt
    tokens: NonNegativeInt
    seconds: NonNegativeFloat
    ttft: NonNegativeFloat
    decode: NonNegativeFloat
    e2e: NonNegativeFloat
    visible: NonNegativeFloat | None = None
    reasoning_tokens: NonNegativeInt | None = None
    reasoning_chunks: NonNegativeInt | None = None
    thinking: bool | None = None
    temperature: NonNegativeFloat | None = None
    effort: Literal["", "low", "medium", "high"] | None = None
    limit: PositiveInt | None = None
    finish: Literal["stop", "length"] | None = None

    def attempt(self, group: str, answer: str | None) -> Attempt:
        reuse = self.task in ("reuse-deps", "reuse2-cache", "context-reuse")
        return Attempt(
            case=self.task,
            family="context" if group == "context" else self.task.split("-")[-1],
            status="pass" if self.passed else "fail",
            outcomes={"correctness": "pass" if self.passed else "fail"},
            checks={"legacy_passed": self.passed},
            flags=[group],
            fixture=digest([PROTOCOL, group, self.task]),
            cap=self.limit,
            cache="reuse" if reuse else "fresh",
            finish=self.finish,
            answer_hash=hashlib.sha256(answer.encode()).hexdigest() if answer is not None else None,
            metrics={
                "input_tokens": self.prompt,
                "output_tokens": self.tokens,
                "elapsed_s": self.seconds,
                "ttft_s": self.ttft,
                "visible_s": self.visible,
                "reasoning_tokens": self.reasoning_tokens,
                "reasoning_chunks": self.reasoning_chunks,
                "estimated_tps": self.decode,
                "decode_tps": None,
                "e2e_tps": self.e2e,
            },
        )


def _summary(rows: list[_Row], group: str) -> dict:
    counted = rows[1:]
    result = {
        "model": rows[0].model,
        "passed": sum(row.passed for row in counted),
        "seconds": round(sum(row.seconds for row in counted), 2),
        "median_decode": median(row.decode for row in counted),
    }
    if group == "coding":
        result["ttft"] = [row.ttft for row in counted[-3:]]
    return result


def _answers(path: Path, expected: list, group: str, evidence: dict[str, Value]) -> dict[str, str]:
    """Require the same ordered batch, including warmup and any trailing summary."""
    key = f"{group}_log"
    evidence[key + "_sha256"] = None
    if not path.is_file():
        evidence[key] = "missing"
        return {}
    raw = path.read_bytes()
    evidence[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
    bodies = {}
    evidence[key] = "mismatch"
    try:
        log = [json.loads(line) for line in raw.splitlines()]
        for row in log:
            if not isinstance(row, dict):
                return {}
            if "task" in row:
                body = row.pop("answer", None)
                if not isinstance(body, str):
                    return {}
                bodies[row["task"]] = body
        if digest(log) != digest(expected):
            return {}
    except (ValueError, TypeError):
        return {}
    evidence[key] = "matched"
    return bodies


def _parse(source: Path, report: Path, profile: str) -> tuple[Run, dict[str, str]]:
    raw = report.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw)
    command = data["command"].split()
    launcher = next((name for name in LAUNCHERS if name in command), None)
    evidence: dict[str, Value] = {
        "source": f"reports/dec-2026/{profile}.json",
        "source_sha256": sha,
        "launcher": launcher,
        "command_sha256": hashlib.sha256(data["command"].encode()).hexdigest(),
    }
    first = _Row.model_validate(data["requests"][0])
    run = Run(
        id=f"legacy-dec-{profile}-{sha[:12]}",
        profile=profile,
        engine=LAUNCHERS[launcher] if launcher else "unknown",
        model=safe_alias(first.model),
        protocol=PROTOCOL,
        evaluator="coding-probe.py-dec-2026",
        settings={
            "timing": "legacy-dec-stream-v1",
            "concurrency": 1,
            "usage": "openai-completion",
            "thinking": first.thinking,
            "effort": first.effort or None,
            "temperature": first.temperature,
            "limit": first.limit,
        },
        attempts=[],
    )
    answers = {}
    for group, field, summary, suffix in (
        ("coding", "requests", "summary", ".jsonl"),
        ("repair", "repair_requests", "repairs", ".repairs.jsonl"),
        ("context", "context", None, ".context.jsonl"),
    ):
        if field not in data and (summary is None or summary not in data):
            continue
        rows = [_Row.model_validate(row) for row in data[field]]
        if tuple(row.task for row in rows) != ("warmup", *CASES[group]):
            raise ValueError("unexpected tasks")
        if group == "context":
            run.settings["context_output_limit"] = rows[0].limit
        for row in rows:
            if (row.model, row.thinking, row.effort, row.temperature) != (
                first.model,
                first.thinking,
                first.effort,
                first.temperature,
            ) or row.limit != (rows[0].limit if group == "context" else first.limit):
                raise ValueError("inconsistent profile")
        expected = list(data[field])
        if summary:
            if data[summary] != _summary(rows, group):
                raise ValueError("inconsistent summary")
            evidence[f"{group}_request_seconds"] = data[summary]["seconds"]
            evidence[f"{group}_median_estimated_tps"] = data[summary]["median_decode"]
            expected.append(data[summary])
        bodies = _answers(source / "logs/dec" / (report.stem + suffix), expected, group, evidence)
        for row in rows[1:]:
            answer = bodies.get(row.task)
            attempt = row.attempt(group, answer)
            run.attempts.append(attempt)
            if answer is not None:
                answers[attempt.key] = answer
    run.evidence = evidence
    # The source records request time only. Campaign wall time is unknown.
    return run, answers


def import_legacy(root: Path, source: Path) -> list[Run]:
    """Import one immutable result per compact report. Logs are optional local evidence."""
    reports = sorted((source / "reports/dec-2026").glob("*.json"))
    if not reports:
        raise ValueError("no December reports found")
    results = []
    for report in reports:
        profile = safe_alias(report.stem)
        try:
            run, answers = _parse(source, report, profile)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            # Validation errors can include the raw source values.
            raise ValueError(f"invalid December report for {profile}") from None
        existing = (root / "results" / f"{run.id}.json").exists()
        if existing:
            saved = history.read(root, run.id)
            if saved.evidence.get("source_sha256") != run.evidence["source_sha256"]:
                raise ValueError(f"source digest mismatch for {profile}")
            run = saved
        for attempt in run.attempts:
            if attempt.key not in answers or attempt.answer_hash is None:
                continue
            body = answers[attempt.key]
            path = root / ".local/answers" / run.id / (attempt.key + ".txt")
            if hashlib.sha256(body.encode()).hexdigest() != attempt.answer_hash:
                raise ValueError(f"source answer changed for {run.id} {attempt.key}")
            if path.exists():
                if path.read_bytes() != body.encode():
                    raise ValueError(f"local answer changed for {run.id} {attempt.key}")
            else:
                history.atomic(path, body, create=True)
        if not existing:
            history.finish(root, run)
        results.append(run)
    return results
