"""Descriptive, order-only matching for a private Infernix journal window."""

import json
import re
from pathlib import Path
from statistics import median

import typer

from . import history, tasks, workloads
from .domain import Attempt, Run

_EVENT = re.compile(r"\breq#(\d+) (started|done) \| (.*)")
_COUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
_START = re.compile(
    rf"openai-chat stream \| (\d+) messages? \| max output ({_COUNT})"
    rf" \| thinking (\w+), budget ({_COUNT})(?: \| tools (\d+))?"
)
_TOKENS = re.compile(rf"prompt ({_COUNT}) \| output ({_COUNT}) \| cache ({_COUNT})(?: \(.*\))?")
_THINK = re.compile(rf"thinking ({_COUNT})/({_COUNT})(?:, control ({_COUNT}))?")
_ACCEPT = re.compile(rf"[\w -]+ accepted ({_COUNT})/({_COUNT})(?: \(.*\))?")
_DECODE = re.compile(r"decode (\d+(?:\.\d+)?)(k?) tok/s")
_TIME = re.compile(r"(?:TTFT|total) (?:(\d+)m )?(\d+(?:\.\d+)?) ?(ms|s)")
_LOOP = re.compile(
    rf"reasoning loop after ({_COUNT}) thinking tokens \(\d+% repeated\), (concluded|stopped)"
)


def _count(text: str) -> int:
    return int(text.replace(",", ""))


def _pairs(before: bytes, after: bytes):
    if not before.endswith(b"\n") or not after.startswith(before) or not after.endswith(b"\n"):
        raise ValueError("Snapshots must be complete and cumulative.")
    last = next((s for s in reversed(before.decode().splitlines()) if "req#" in s), None)
    previous = _EVENT.search(last) if last else None
    if last and (not previous or previous[2] != "done"):
        raise ValueError("The opening snapshot includes an unfinished request.")
    expected = int(previous[1]) + 1 if previous else 1
    pending = None
    for line in after[len(before) :].decode().splitlines():
        if "req#" not in line:
            continue
        event = _EVENT.search(line)
        if (
            not event
            or line.count("req#") != 1
            or int(event[1]) != expected
            or (event[2] == "started") != (pending is None)
        ):
            raise ValueError("Incomplete, overlapping or out-of-order requests.")
        if pending is None:
            pending = event[3]
        else:
            yield pending, event[3]
            pending = None
            expected += 1
    if pending is not None:
        raise ValueError("The closing snapshot includes an unfinished request.")


def _request(pair, effort, cap, budget, tools, messages):
    start, done = pair
    header = _START.fullmatch(start)
    if (
        not header
        or (messages is not None and int(header[1]) != messages)
        or _count(header[2]) != cap
        or header[3] != effort
        or _count(header[4]) != budget
        or int(header[5] or 0) != tools
    ):
        raise ValueError("Unexpected request shape, effort, output cap or thinking budget.")

    fields = done.split(" | ")
    tokens = _TOKENS.fullmatch(" | ".join(fields[2:5]))
    if (
        fields[0] != "openai-chat"
        or not tokens
        or any(f.startswith(("prompt ", "output ", "cache ")) for f in fields[5:])
    ):
        raise ValueError("Missing completion or token counters.")
    prompt, output, cache = map(_count, tokens.groups())

    def field(prefix, pattern):
        values = [s for s in fields if s.startswith(prefix)]
        if not values:
            return None
        match = pattern.fullmatch(values[0])
        if len(values) != 1 or not match:
            raise ValueError("Malformed or duplicate counter.")
        return match

    def seconds(name):
        match = field(name, _TIME)
        if not match:
            return None
        return 60 * int(match[1] or "0") + float(match[2]) / (1000 if match[3] == "ms" else 1)

    thinking = field("thinking ", _THINK)
    if (
        not thinking
        or _count(thinking[2]) != budget
        or _count(thinking[1]) > min(output, budget)
        or cache > prompt
        or output > cap
    ):
        raise ValueError("Unexpected token counters or budget.")
    decode = field("decode ", _DECODE)
    loop = field("reasoning loop", _LOOP)
    accepted = [m for f in fields if (m := _ACCEPT.fullmatch(f))]
    if len(accepted) > 1 or accepted and _count(accepted[0][1]) > _count(accepted[0][2]):
        raise ValueError("Invalid speculation counters.")
    controls = _count(thinking[3] or "0")
    duration = seconds("total ")
    return {
        "ttft_s": seconds("TTFT "),
        "budget_hit": _count(thinking[1]) == budget,
        "controlled_response_s": duration if controls else 0,
        "loop_response_s": duration if loop else 0,
        "input_tokens": prompt,
        "output_tokens": output,
        "cached_tokens": cache,
        "engine_thinking": _count(thinking[1]),
        "control_tokens": controls,
        "loop": loop[2] if loop else None,
        "decode": float(decode[1]) * (1000 if decode[2] else 1) if decode else None,
        "accepted": _count(accepted[0][1]) if accepted else None,
        "drafted": _count(accepted[0][2]) if accepted else None,
    }


def _summary(rows):
    def total(key):
        return sum(r[key] for r in rows) if all(r[key] is not None for r in rows) else None

    accepted, drafted = total("accepted"), total("drafted")
    return {
        "requests": len(rows),
        "first_ttft_s": rows[0]["ttft_s"],
        "loop_response_s": total("loop_response_s"),
        "controlled_response_s": total("controlled_response_s"),
        "budget_hits": sum(r["budget_hit"] for r in rows),
        "controlled_requests": sum(r["control_tokens"] > 0 for r in rows),
        "engine_thinking": total("engine_thinking"),
        "control_tokens": total("control_tokens"),
        "loops_concluded": sum(r["loop"] == "concluded" for r in rows),
        "loops_stopped": sum(r["loop"] == "stopped" for r in rows),
        "median_decode_tps": round(median(r["decode"] for r in rows), 3)
        if all(r["decode"] is not None for r in rows)
        else None,
        "accepted": accepted,
        "drafted": drafted,
        "mixed_acceptance": accepted / drafted if drafted else None,
    }


def _sent_probes(run: Run) -> list[Attempt]:
    """Mirror workloads.probe's independent prerequisite chains for sessions A and B."""
    results = run.evidence.get("probe_results")
    if not isinstance(results, str) or not results:
        raise ValueError("Missing preflight results.")
    sent = []
    failed = set()
    passes = 0
    for probe, result in zip(workloads.probe_plan(), results.split(", "), strict=True):
        name, _, outcome = result.partition(" ")
        session = probe.case.split("-")[1]
        if name != probe.case:
            raise ValueError("Unexpected preflight order.")
        if session in failed:
            if outcome != "missing_prerequisite":
                raise ValueError("Expected a skipped probe.")
            continue
        if outcome == "invalid_response":
            failed.add(session)
        elif outcome == "pass":
            passes += 1
        else:
            raise ValueError("Unexpected preflight outcome.")
        sent.append(probe)
    if run.evidence.get("probe_passes") != passes:
        raise ValueError("Preflight counts disagree.")
    return sent


def _completed(job: Attempt) -> bool:
    if job.status in ("pass", "fail"):
        return True
    return (
        (job.status, job.error) == ("error", "adjudication_pending")
        and bool(job.answer_hash)
        and (job.metrics.get("review_pending") or 0) > 0
        and job.checks.get("no_pending") is False
    )


def summary(run: Run, before: bytes, after: bytes):
    """Check preliminary calls separately, then balance every Pi job."""
    effort = run.settings.get("mapped_effort")
    cap = run.settings.get("pi_output_limit")
    budget = run.evidence.get("thinking_budget")
    if (
        run.protocol not in ("screen-v1", "full-v1")
        or run.engine != "infernix"
        or run.settings.get("concurrency") != 1
        or run.settings.get("timing") != "pi-json-v1"
        or run.evidence.get("preflight") != "verified"
        or not run.ended
        or run.interrupted
        or effort not in ("low", "medium", "high", "xhigh")
        or run.evidence.get("reasoning") != effort
        or type(cap) is not int
        or type(budget) is not int
        or not 0 < budget <= cap
        or tuple(a.case for a in run.attempts) != tasks.SUITES[run.protocol.removesuffix("-v1")]
        or any(a.trial != 1 for a in run.attempts)
        or not all(_completed(a) for a in run.attempts)
    ):
        raise ValueError(
            "Need a completed sequential Infernix thinking screen or full run with reviewed evidence."
        )
    pairs = list(_pairs(before, after))
    probes = _sent_probes(run)
    counts: list[int] = []
    for job in run.attempts:
        n = job.metrics.get("bridge_requests")
        if type(n) is not int or n < 1:
            raise ValueError("Missing Pi request count.")
        counts.append(n)
    if len(pairs) != len(probes) + sum(counts):
        raise ValueError("Expected the recorded preflight requests plus all Pi requests.")
    for probe, pair in zip(probes, pairs[: len(probes)], strict=True):
        if not probe.cache:
            raise ValueError("Missing probe stage.")
        tools, messages = {"fresh": (1, 1), "reuse": (1, 4), "resume": (0, 7)}[probe.cache]
        _request(pair, effort, probe.cap, 1536, tools, messages)
    offset = len(probes)
    jobs = {}
    all_rows = []
    for job, n in zip(run.attempts, counts, strict=True):
        rows = [
            _request(pair, effort, cap, budget, 4, 2 if i == 0 else None)
            for i, pair in enumerate(pairs[offset : offset + n])
        ]
        for key in ("input_tokens", "output_tokens", "cached_tokens"):
            if sum(r[key] for r in rows) != job.metrics.get(key):
                raise ValueError("Job counters disagree with Pi.")
        jobs[job.key] = {
            **_summary(rows),
            "pi_reasoning": job.metrics.get("reasoning_tokens"),
            "adjudication_pending": job.error == "adjudication_pending",
        }
        offset += n
        all_rows.extend(rows)
    reasoning = [job["pi_reasoning"] for job in jobs.values()]
    overall = _summary(all_rows)
    overall["pi_reasoning"] = (
        sum(n for n in reasoning if n is not None) if None not in reasoning else None
    )
    return {
        "diagnostic": "infernix-journal-v1",
        "correlation": "order-and-counters-only",
        "run": run.id,
        "preflight_excluded": len(probes),
        "preflight_skipped": len(workloads.probe_plan()) - len(probes),
        "attempts_covered": len(jobs),
        "adjudication_pending": sum(a.error == "adjudication_pending" for a in run.attempts),
        "effort": effort,
        "output_limit": cap,
        "thinking_budget": budget,
        "jobs": jobs,
        "overall": overall,
    }


def command(ctx: typer.Context, run: str, before: Path, after: Path):
    """Inspect two cumulative journal snapshots offline. No request hashes or sidecar import."""
    try:
        result = summary(history.read(ctx.obj, run), before.read_bytes(), after.read_bytes())
        text = json.dumps(result, indent=2, allow_nan=False)
    except (ValueError, TypeError, OSError, OverflowError):
        typer.echo("Missing, unsupported or mismatched sequential run evidence.", err=True)
        raise typer.Exit(2) from None
    typer.echo(text)
