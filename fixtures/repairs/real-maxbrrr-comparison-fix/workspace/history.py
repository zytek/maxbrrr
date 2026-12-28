"""Markdown comparison rows for matched speed-v1 attempts."""

from dataclasses import dataclass, field


@dataclass
class Attempt:
    key: str
    metrics: dict[str, int | float | None]
    status: str = "pass"
    finish: str | None = "stop"
    flags: list[str] = field(default_factory=list)


def fmt(v):
    return "—" if v is None else f"{v:.4g}" if isinstance(v, float) else str(v)


def compare(pairs: list[tuple[Attempt, Attempt]]) -> str:
    out = []
    for a, b in pairs:
        state = f"{a.status} → {b.status}"
        if a.status != "pass" or b.status != "pass":
            note = (
                "new failure"
                if a.status == "pass" and b.status == "fail"
                else "inconclusive or changed outcome"
            )
            out.append(f"| {a.key} | {state} | {note} | — | — | — |")
            continue
        counts = a.metrics.get("output_tokens"), b.metrics.get("output_tokens")
        flags = set(a.flags + b.flags)
        comparable = not (flags - {"cache_unknown", "unverified_decode"})
        lengths = all(counts) and min(v or 0 for v in counts) >= 0.9 * max(v or 0 for v in counts)
        for k in (
            "output_tokens",
            "ttft_s",
            "visible_s",
            "tool_s",
            "elapsed_s",
            "decode_tps",
            "e2e_tps",
        ):
            v, w = a.metrics.get(k), b.metrics.get(k)
            if v is None and w is None:
                continue
            delta = "—"
            ok = comparable
            if k.endswith("_tps"):
                ok = ok and lengths and a.finish == b.finish
            if k == "decode_tps":
                ok = ok and not any(t.metrics.get("reasoning_tokens") for t in (a, b))
            if ok and v and w is not None:
                pct = 100 * (w / v - 1)
                delta = f"{pct:+.1f}%"
                warn, reg = {"ttft_s": (15, 30), "elapsed_s": (10, 20), "decode_tps": (5, 10)}.get(
                    k, (float("inf"), float("inf"))
                )
                loss = -pct if k.endswith("_tps") else pct
                if loss >= reg - 1e-8:
                    delta += " candidate"
                elif loss >= warn - 1e-8:
                    delta += " warning"
            out.append(f"| {a.key} | {state} | {k} | {fmt(v)} | {fmt(w)} | {delta} |")
        if flags:
            out.append(f"| {a.key} | flags | {', '.join(sorted(flags))} | — | — | — |")
    return "\n".join(out) + "\n"
