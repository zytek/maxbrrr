"""Client phase measurements v1. Store durations only, never stream content."""

from dataclasses import dataclass, field

from .domain import Metrics

COLUMNS = {
    "phase_wait_s": "Wait",
    "phase_reasoning_s": "Reasoning",
    "phase_answer_s": "Answer",
    "phase_call_s": "Call data",
    "phase_other_s": "Mixed",
    "phase_tools_s": "Tools",
    "phase_recovery_s": "After failure",
    "validation_s": "Validation",
}


@dataclass
class Payload:
    last: float | None = None
    kind: str = ""
    durations: dict[str, float] = field(default_factory=dict)

    def add(self, arrival: float, reasoning: bool, answer: bool, call: bool):
        kinds = [
            k for k, on in (("reasoning", reasoning), ("answer", answer), ("call", call)) if on
        ]
        kind = kinds[0] if len(kinds) == 1 else "other"
        if self.last is None:
            self.durations.update(wait=arrival, other=0.0)
        elif arrival > self.last:
            bucket = kind if kind == self.kind else "other"
            self.durations[bucket] = self.durations.get(bucket, 0.0) + arrival - self.last
        self.last = arrival
        self.kind = kind


def aggregate(rows: list[Payload]) -> Metrics:
    if not rows or any(row.last is None for row in rows):
        return {}
    totals: Metrics = {"phase_version": 1, "phase_requests": len(rows)}
    for name in ("wait", "reasoning", "answer", "call", "other"):
        values = [r.durations[name] for r in rows if name in r.durations]
        totals[f"phase_{name}_s"] = sum(values) if values else None
    return totals


def union(intervals: list[tuple[float, float]]) -> float:
    total = end = 0.0
    for left, right in sorted(intervals):
        total += max(0.0, right - max(left, end))
        end = max(end, right)
    return total


def report(attempts):
    from .history import fmt

    if not any(a.metrics.get("phase_version") == 1 for a in attempts):
        return []
    lines = [
        "",
        "## Observed client phases · v1 · seconds",
        "",
        "| Attempt | Requests | " + " | ".join(COLUMNS.values()) + " |",
        "|---|---:|" + "---:|" * len(COLUMNS),
    ]
    for a in attempts:
        metrics = a.metrics if a.metrics.get("phase_version") == 1 else {}
        values = [fmt(metrics.get(k)) for k in ("phase_requests", *COLUMNS)]
        lines.append(f"| {a.key} | " + " | ".join(values) + " |")
    return [
        *lines,
        "",
        "Wait sums time to first payload per request. Spans use adjacent payload arrivals. Mixed includes transitions. A dash means no measurable span. Tools count overlapping executions once. After failure spans the first recognized failing test through settlement and overlaps other phases.",
    ]


def comparison(pairs):
    from .history import fmt

    rows = [
        (a, b)
        for a, b in pairs
        if a.status == b.status == "pass"
        and a.metrics.get("phase_version") == b.metrics.get("phase_version") == 1
    ]
    if not rows:
        return []
    lines = [
        "",
        "## Time and work on matched passes · phases v1",
        "",
        "| Observation | Pairs | A total | B total | B − A |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, label in {
        "validated_s": "Through grading (s)",
        "elapsed_s": "Request/session (s)",
        "output_tokens": "Output tokens",
        "reasoning_tokens": "Reasoning tokens",
        "tool_calls": "Tool calls",
        **{k: f"{v} (s)" for k, v in COLUMNS.items()},
    }.items():
        both = [
            (a.metrics[k], b.metrics[k])
            for a, b in rows
            if all(z.metrics.get(k) is not None for z in (a, b))
        ]
        if both:
            x, y = map(sum, zip(*both, strict=True))
            lines.append(f"| {label} | {len(both)} | {fmt(x)} | {fmt(y)} | {fmt(y - x)} |")
    complete = [
        (a, b)
        for a, b in rows
        if all((z.metrics.get(k) or 0) > 0 for z in (a, b) for k in ("elapsed_s", "output_tokens"))
    ]
    if complete:

        def totals(index, key):
            return sum(pair[index].metrics[key] for pair in complete)

        time_ratio = totals(1, "elapsed_s") / totals(0, "elapsed_s")
        output_ratio = totals(1, "output_tokens") / totals(0, "output_tokens")
        lines.extend(
            [
                "",
                f"Across {len(complete)} matched passes with usage, B took {time_ratio:.2f}× A’s summed request or session time and produced {output_ratio:.2f}× the output tokens. Output per elapsed second was {output_ratio / time_ratio:.2f}× A’s rate. This includes waiting and tool time. Tokenizers may differ.",
            ]
        )
    return [
        *lines,
        "",
        "Each row uses pairs with both observations. Fewer tokens or calls can shorten a run independently of decode speed. Recovery overlaps other spans.",
    ]
