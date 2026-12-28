"""Client-only upstream checks. Never put native timings or verdicts in local rankings."""

import asyncio
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from time import perf_counter

import httpx
import typer

from . import config, history, inventory
from .domain import Attempt, Run, digest, identifier, safe_alias, utc

BENCHY = "e9be344578cec17745066b220798b80a0d2686d3"
NINFER = "06013e643f84b02ed73b3b01a21ff26dfb3aa224"
HIBANA = "bf8805dd6ffa41e9bbc38cbfe343f035bf27e80c"
LOSSY = "22efc1107ba52e7292bb3ddde33ddb7ccb8ef14b1710d5746bc441422475e652"
SEED = 7632647173703958409
# NInfer run_serve_corpus.sampling_arguments("stochastic") sets server defaults.
SAMPLING = {
    "temperature": 0.6,
    "top_p": 0.95,
    "top_k": 20,
    "min_p": 0,
    "presence_penalty": 1.0,
    "frequency_penalty": 0,
}
FIXTURES = {
    "text_smoke_zh": ("c5d5a16e3dd26a47c67a5da30b803739404611dafe1e753a9ccb982befb3ac7a", 8),
    "scenario_structured_jsonl": (
        "2cf0c34853c8fe66851c2aabf57e8e3fa8e8c197b0c6c8305dac589e09900d2b",
        8192,
    ),
}
_INVALID = (
    ValueError,
    TypeError,
    IndexError,
    KeyError,
    AttributeError,
    RecursionError,
    OverflowError,
)


def _require(ok):
    if not ok:
        raise ValueError("unexpected upstream data")


def _number(value, *, integer=False, minimum=0):
    _require(type(value) is int or (not integer and type(value) is float))
    _require(math.isfinite(value) and value >= minimum)
    return value


def _inputs(source: Path):
    # Load only the two immutable data files. Never import a sibling checkout's code.
    requests = []
    for case, (sha, cap) in FIXTURES.items():
        data = (source / "examples/cli/messages" / f"{case}.json").read_bytes()
        _require(hashlib.sha256(data).hexdigest() == sha)
        requests.append((Attempt(case=case, cap=cap, fixture=sha), json.loads(data)))
    return requests


def _check(response: dict, model: str, a: Attempt):
    _require(response.get("model", model) == model and "error" not in response)
    (choice,) = response["choices"]
    message = choice["message"]
    content = message["content"]
    _require(isinstance(content, str) and content.strip() and not message.get("tool_calls"))
    _require(choice["finish_reason"] in ("stop", "length"))
    a.finish = choice["finish_reason"]
    usage = response["usage"]
    n = _number(usage["completion_tokens"], integer=True, minimum=1)
    prompt = _number(usage["prompt_tokens"], integer=True, minimum=1)
    _require(_number(usage.get("total_tokens", n + prompt), integer=True) == n + prompt)
    a.metrics.update(input_tokens=prompt, output_tokens=n)
    timing = response.get("timings") or {}
    if "predicted_per_second" in timing:
        _require(_number(timing["predicted_n"], integer=True) == n)
        a.metrics["server_tps"] = _number(timing["predicted_per_second"])
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    counts = [_number(v, integer=True) for v in (cached, timing.get("cache_n")) if v is not None]
    if any(counts):
        a.flags.append("observed_reuse")
    if counts:
        _require(len(set(counts)) == 1 and counts[0] <= prompt)
        a.metrics["cached_tokens"] = counts[0]
    details = usage.get("completion_tokens_details") or {}
    reasoning = [
        count
        for count in (usage.get("reasoning_tokens"), details.get("reasoning_tokens"))
        if count is not None
    ]
    for count in reasoning:
        _require(_number(count, integer=True) <= n and count == reasoning[0])
    a.metrics["reasoning_tokens"] = reasoning[0] if reasoning else None
    tail = ((message.get("reasoning_content") or message.get("reasoning") or "") + content)[-1024:]
    # NInfer run_serve_corpus.repeated_suffix, same search order and tail bound.
    for width in range(16, min(256, len(tail) // 4) + 1):
        unit = tail[-width:]
        if unit.strip() and tail.endswith(unit * 4):
            a.metrics["repeated_suffix_width"] = width
            a.flags.append("repetitive")
            break
    a.checks["no_reasoning"] = not (
        message.get("reasoning_content") or message.get("reasoning") or any(reasoning)
    )
    if not a.checks["no_reasoning"]:
        a.flags.append("reasoning_mismatch")
    a.checks["within_cap"] = n <= (a.cap or 0)
    if a.case == "scenario_structured_jsonl":
        a.checks["full_budget"] = n == a.cap
    a.status = "pass" if all(a.checks.values()) else "fail"


async def _send(
    http: httpx.AsyncClient, p: config.Profile, a: Attempt, messages: list, timeout: float
):
    body = {
        "model": p.model,
        "messages": messages,
        "max_completion_tokens": a.cap,
        "seed": SEED,
        "stream": False,
        "enable_thinking": False,
    }
    req = http.build_request("POST", p.url + "/chat/completions", json=body)
    a.request_hash = hashlib.sha256(req.content).hexdigest()
    start = perf_counter()
    try:
        async with asyncio.timeout(timeout):
            response = await http.send(req)
        a.metrics["elapsed_s"] = perf_counter() - start
        response.raise_for_status()
        _check(response.json(), p.model, a)
    except (httpx.TimeoutException, TimeoutError):
        a.status, a.error = "error", "timeout"
    except httpx.HTTPError:
        a.status, a.error = "error", "http_error"
    except _INVALID:
        a.status, a.error = "error", "invalid_response"
    finally:
        a.metrics.setdefault("elapsed_s", perf_counter() - start)


async def _run(root: Path, profile: str, source: Path, server_spec: Path | None, timeout: float):
    (warmup, first), (sample, second) = _inputs(source)
    name, p = config.load_profile(root, profile, None, None)
    _require(p.engine == "ninfer")
    async with config.client(timeout) as http:
        observed = await config.discover(http, p)
        settings = config.settings(p.model_copy(update={"sampling": {}}), False, timeout)
        settings.update(
            reasoning="off",
            seed=SEED,
            cache="off",
            stream=False,
            timing="http-nonstream-v1",
            source_revision=NINFER,
            kind="adapted-subset",
        )
        conflicts = config.conflicts(p, settings, observed)
        for parameter, target in SAMPLING.items():
            settings[f"target_{parameter}"] = target
            actual = observed.get(f"runtime_generation_sampling_{parameter}")
            if (type(actual) is float or type(actual) is int) and not math.isclose(
                actual, target, rel_tol=1e-6
            ):
                conflicts.append(f"sampling_{parameter}")
        r = Run(
            profile=name,
            engine=p.engine,
            model=safe_alias(p.model),
            protocol="ninfer-jsonl-c1-v1",
            evaluator=config.revision(),
            settings=settings,
            evidence=observed,
            conflicts=conflicts,
            machine=inventory.attach(config.machine(), p.url, server_spec),
            warmup=warmup,
            attempts=[sample],
        )
        try:
            for a, messages in ((warmup, first), (sample, second)):
                a.status = "running"
                await _send(http, p, a, messages, timeout)
                if "reasoning_mismatch" in a.flags:
                    r.conflicts.append("reasoning")
                if "observed_reuse" in a.flags and "cache" not in r.conflicts:
                    r.conflicts.append("cache")
                if a.status != "pass":
                    break
        finally:
            for a in (warmup, sample):
                if a.status == "running":
                    a.status = "interrupted"
                    r.interrupted = True
            r.ended = utc()
            r.duration_s = sample.metrics.get("elapsed_s")
            history.atomic(
                root / "upstream" / f"{r.id}.json", r.model_dump_json(indent=2) + "\n", create=True
            )
        return r


def _ninfer(data, revision):
    _require(
        revision == NINFER
        and data["artifact_type"] == "ninfer_serve_concurrency_bench_point"
        and data["schema_version"] == 5
    )
    suite = data["suite"]
    _require(suite in ("decode-saturation", "context-profile", "corpus-makespan"))
    requests = data["requests"]
    _require(requests and len(requests) == _number(data["request_count"], integer=True))
    width = _number(data["concurrency"], integer=True, minimum=1)
    _require(suite != "decode-saturation" or len(requests) == width)
    rows = []
    for req in requests:
        row = {
            key: _number(req[key], integer=True)
            for key in ("seed", "requested_output_tokens", "prompt_tokens", "completion_tokens")
        }
        _require(
            req["finish_reason"] in ("length", "stop")
            and 0 < row["completion_tokens"] <= row["requested_output_tokens"]
        )
        row.update(
            fixture=safe_alias(req["fixture"]),
            finish=req["finish_reason"],
            elapsed_s=_number(req["elapsed_seconds"]),
        )
        rows.append(row)
    for key in ("prompt_tokens", "completion_tokens"):
        _require(sum(row[key] for row in rows) == data["totals"][key])
    settings = {
        k: safe_alias(data[k])
        for k in ("model", "sampling_mode", "speculative_mode", "kv_dtype", "proposal_head")
    }
    metrics = data["metrics"]
    if suite == "decode-saturation":
        steady = metrics["steady"]
        _require((_number(steady["intervals"], integer=True) > 0) == (steady["seconds"] > 0))
        rates = {
            "wave_makespan_s": _number(metrics["wave_makespan_seconds"]),
            "steady_seconds": _number(steady["seconds"]),
            "steady_decode_tps": _number(steady["decode_tokens_per_second"])
            if steady["intervals"]
            else None,
        }
    else:
        rates = {
            "makespan_s": _number(metrics["makespan_seconds"]),
            "workload_decode_tps": _number(metrics["decode_tokens_per_second"]),
        }
    return {
        "engine": "ninfer",
        "source_revision": NINFER,
        "revision_source": "operator",
        "suite": suite,
        "scoring": "concurrency-v5",
        "concurrency": width,
        "settings": settings,
        "requests": rows,
        "metrics": rates,
    }


def _hibana(card):
    m = card["manifest"]
    _require(m["source"] == HIBANA and m["dirty"] is False and m["workload_sha256"] == LOSSY)
    _require(card["verdict"] in ("exact", "fast", "rejected", "undecided"))
    _require(card["stage"] in (None, "screen", "full"))
    _require(re.fullmatch(HIBANA + r"(?:\+dirty-[a-f0-9]{12})?", m["engine"]))
    arms = {}
    for arm in ("baseline", "candidate"):
        _require(m[arm]["profile"] in ("exact", "fast", "throughput"))
        setup = m["arms"][arm]
        arms[arm] = {"profile": m[arm]["profile"], "settings_sha256": digest(setup)}
        plan = setup.get("plan", {})
        if "spec" in plan:
            arms[arm]["draft_tokens"] = _number(plan["spec"], integer=True)
        for key in ("proposer", "draft_precision"):
            if plan.get(key):
                arms[arm][key] = safe_alias(plan[key])
    metrics = {}
    if card["layer1"]:
        stats = card["layer1"]["all"]
        metrics.update(kl=_number(stats["kl"], minimum=-1), argmax=_number(stats["argmax"]))
        _require(metrics["argmax"] <= 1)
    if card["layer2"]:
        speed = card["layer2"]["decode_tps"]
        lo, hi = speed["ci95"]
        metrics.update(
            decode_ratio=_number(speed["ratio"]),
            low95=_number(lo),
            high95=_number(hi),
            pairs=_number(speed["n"], integer=True, minimum=1),
        )
        _require(0 < lo <= hi and metrics["decode_ratio"] > 0)
    tasks = []
    if card["layer3"]:
        tasks = [safe_alias(k) for k in card["layer3"]["tasks"]]
        pooled = card["layer3"]["pooled"]
        metrics.update({k: _number(pooled[k], integer=True) for k in ("wins", "losses", "n")})
        metrics.update(delta_pp=_number(pooled["delta"], minimum=-100), p=_number(pooled["p"]))
        _require(metrics["n"] > 0 and metrics["wins"] + metrics["losses"] <= metrics["n"])
        _require(metrics["p"] <= 1 and metrics["delta_pp"] <= 100)
    _require(metrics)
    return {
        "engine": "hibana",
        "source_revision": HIBANA,
        "revision_source": "manifest",
        "scoring": "lossy-gate-v3",
        "workload_sha256": LOSSY,
        "engine_build": m["engine"],
        "target": safe_alias(m["target"]),
        "arms": arms,
        "stage": card["stage"],
        "tasks": tasks,
        "metrics": metrics,
        "upstream_verdict": card["verdict"],
    }


def _benchy_metric(metric):
    if metric is None:
        return None
    samples = metric["values"]
    _require(isinstance(samples, list) and samples)
    values = [_number(v) for v in samples]
    for key, actual in (("mean", statistics.mean(values)), ("std", statistics.pstdev(values))):
        _require(math.isclose(_number(metric[key]), actual, rel_tol=1e-6, abs_tol=1e-8))
    return {"mean": metric["mean"], "std": metric["std"], "n": len(values)}


def _benchy(data, revision):
    """Retain configured shapes and upstream metrics only. Cache hits are not attested."""
    _require(revision == BENCHY)
    mode = data["latency_mode"]
    prefix = data["prefix_caching_enabled"]
    _require(mode in ("none", "api", "generation") and type(prefix) is bool)
    width = _number(data["max_concurrency"], integer=True, minimum=1)
    _require(isinstance(data["benchmarks"], list) and data["benchmarks"])
    rows = []
    for item in data["benchmarks"]:
        row = {
            k: _number(item[k], integer=True, minimum=0 if k == "context_size" else 1)
            for k in ("concurrency", "context_size", "prompt_size", "response_size")
        }
        load = item["is_context_prefill_phase"]
        _require(type(load) is bool and row["concurrency"] <= width)
        _require(not load or (prefix and row["context_size"] > 0))
        metrics = {
            k: _benchy_metric(item[k])
            for k in ("pp_throughput", "tg_throughput", "tg_req_throughput", "e2e_ttft")
        }
        _require(metrics["e2e_ttft"] is not None)
        rows.append(dict(row, is_context_prefill_phase=load, metrics=metrics))
    return {
        "engine": "llama-benchy",
        "source_revision": BENCHY,
        "revision_source": "operator",
        "scoring": "benchy-shapes-v1",
        "settings": {
            "max_concurrency": width,
            "prefix_caching_enabled": prefix,
            "latency_mode": mode,
            "latency_ms": _number(data["latency_ms"]),
        },
        "rows": rows,
        "metrics": {"reported_rows": len(rows)},
    }


def register(app: typer.Typer):
    group = typer.Typer(no_args_is_help=True, help="Separate upstream checks and native summaries.")
    app.add_typer(group, name="upstream")

    @group.command("run")
    def run(
        ctx: typer.Context,
        source: Path = typer.Option(...),
        profile: str = "ninfer-qwen4",
        server_spec: Path | None = None,
        timeout: float = typer.Option(600, min=1, max=7200),
    ):
        """Send the pinned NInfer JSONL C1 subset to an already running NInfer profile."""
        try:
            r = asyncio.run(_run(ctx.obj, profile, source, server_spec, timeout))
        except (*_INVALID, OSError, httpx.HTTPError):
            typer.echo("Check NInfer fixture hashes, profile, inventory and endpoint.", err=True)
            raise typer.Exit(2) from None
        a = r.attempts[0]
        typer.echo(
            f"Adapted NInfer C1 · {r.id} · {a.status} · HTTP {history.fmt(r.duration_s)} s · server {history.fmt(a.metrics.get('server_tps'))} tok/s"
        )
        typer.echo(
            f"Warmup {r.warmup.status if r.warmup else 'absent'} · alerts {', '.join(r.conflicts + a.flags) or 'none'}"
        )
        if a.status != "pass" or r.conflicts:
            raise typer.Exit(1)

    @group.command("import")
    def import_report(ctx: typer.Context, engine: str, path: Path, revision: str | None = None):
        """Import an isolated NInfer, Hibana or llama-benchy summary."""
        try:
            raw = path.read_bytes()
            data = json.loads(raw)
            if engine == "llama-benchy":
                summary = _benchy(data, revision)
            elif engine == "ninfer":
                summary = _ninfer(data, revision)
            else:
                _require(engine == "hibana" and revision is None)
                summary = _hibana(data)
            sha = hashlib.sha256(raw).hexdigest()
            uid = identifier()
            summary.update(id=uid, created=utc(), protocol="native-import-v1", source_sha256=sha)
            history.atomic(
                ctx.obj / ".local" / "upstream" / f"{uid}.json",
                json.dumps({"source": str(path.resolve()), "sha256": sha}),
                create=True,
            )
            history.atomic(
                ctx.obj / "upstream" / f"{uid}.json",
                json.dumps(summary, indent=2, allow_nan=False) + "\n",
                create=True,
            )
        except (*_INVALID, OSError):
            typer.echo("Check upstream report schema, source revision and workload.", err=True)
            raise typer.Exit(2) from None
        typer.echo(f"Native {engine} summary · {uid} · {json.dumps(summary['metrics'])}")
