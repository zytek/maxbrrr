"""Private, single-turn replay. Never execute calls or emit request/response text."""

import argparse
import asyncio
import ipaddress
import json
import math
import os
from collections.abc import AsyncIterator
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Never

import httpx

from . import config, intervals
from .domain import digest
from .stream import Response, stream

_MODES = ("solo", "paired", "serial")
_METRICS = (
    "http_status",
    "ttft_s",
    "last_payload_s",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "reasoning_tokens",
    "draft_tokens",
    "accepted_draft_tokens",
)


def _endpoint(url: str) -> str:
    if os.environ.get("MAXBRRR_API_KEY"):
        raise ValueError("This diagnostic requires a credential-free endpoint.")
    base = httpx.URL(url)
    from .runner import Target

    if not ipaddress.ip_address(base.host).is_loopback:
        Target.lan(base.host)
    if (
        base.scheme not in ("http", "https")
        or "%" in base.host
        or base.userinfo
        or base.query
        or base.fragment
        or base.raw_path not in (b"/v1", b"/v1/")
    ):
        raise ValueError("Expected a numeric LAN or loopback /v1 API base.")
    return str(base.copy_with(path="/v1/chat/completions"))


def _prepare(body: dict, seed: int) -> tuple[dict, str]:
    if (
        not isinstance(body, dict)
        or not isinstance(body.get("model"), str)
        or not body["model"]
        or not isinstance(body.get("messages"), list)
        or not body["messages"]
        or body.get("n", 1) != 1
        or not isinstance(body.get("stream_options", {}), dict)
    ):
        raise ValueError("Expected a single chat request.")
    options = dict(body.get("stream_options", {}), include_usage=True)
    fixed = dict(body, stream=True, seed=seed, stream_options=options)
    # Preserve the order of properties (including tool schemas) sent by HTTPX.
    wire = json.dumps(fixed, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    return json.loads(wire), sha256(wire).hexdigest()


def _functions(response: Response) -> list[dict]:
    return [call["function"] for call in response.calls]


def _summary(response: Response, span: intervals.Span, origin: float, request_hash: str) -> dict:
    tools = _functions(response)
    return {
        "request_sha256": request_hash,
        "start_s": span[0] - origin,
        "duration_s": span[1] - span[0],
        **{key: response.metrics.get(key) for key in _METRICS},
        "finish": response.finish,
        "error": response.error,
        "sha256": digest([response.reasoning, response.text, tools])
        if not response.error
        else None,
        "reasoning_sha256": digest(response.reasoning),
        "content_sha256": digest(response.text),
        "tools_sha256": digest(tools),
        "ids_sha256": digest([call.get("id") for call in response.calls]),
        "reasoning_chars": len(response.reasoning),
        "content_chars": len(response.text),
        "tool_count": len(tools),
    }


def _difference(reference: Response, current: Response) -> dict | None:
    """Compare fields in logical order. Offsets count Unicode characters, not tokens."""
    fields = [
        ("reasoning", reference.reasoning, current.reasoning),
        ("content", reference.text, current.text),
    ]
    for index, (left, right) in enumerate(
        zip(_functions(reference), _functions(current), strict=False)
    ):
        for key in ("name", "arguments"):
            fields.append((f"tools[{index}].{key}", left[key], right[key]))
    for field, a, b in fields:
        if a != b:
            offset = 0
            limit = min(len(a), len(b))
            while offset < limit and a[offset] == b[offset]:
                offset += 1
            return {"field": field, "offset": offset}
    if len(reference.calls) != len(current.calls):
        return {"field": "tool_count"}
    return None


async def _send(
    client: httpx.AsyncClient, url: str, body: dict, timeout_s: float, start: float
) -> tuple[Response, intervals.Span]:
    if (wait := start - perf_counter()) > 0:
        await asyncio.sleep(wait)
    spans: list[intervals.Span] = []
    with intervals.observe(spans):
        try:
            async with asyncio.timeout(timeout_s):
                response = await stream(client, url, body)
        except TimeoutError:
            response = Response(error="timeout")
    return response, spans[0]


async def probe(
    url: str,
    target: dict,
    *,
    seed: int,
    peer: dict | None = None,
    mode: str = "solo",
    repeats: int = 4,
    delay_s: float = 0.1,
    timeout_s: float = 600,
) -> AsyncIterator[dict]:
    """Yield sanitized trials. Only the first scheduled solo can be a reference."""
    endpoint = _endpoint(url)
    if (
        mode not in (*_MODES, "all")
        or (peer is None) != (mode == "solo")
        or type(seed) is not int
        or not 0 <= seed < 2**31
        or type(repeats) is not int
        or repeats < 1
        or not math.isfinite(delay_s)
        or delay_s < 0
        or not math.isfinite(timeout_s)
        or timeout_s <= 0
    ):
        raise ValueError("Invalid probe settings.")
    bodies = {"target": _prepare(target, seed)}
    if peer is not None:
        bodies["peer"] = _prepare(peer, seed)
    reference = None
    async with httpx.AsyncClient(
        timeout=timeout_s, transport=config.transport(), trust_env=False
    ) as client:
        for repeat in range(1, repeats + 1):
            for kind in _MODES if mode == "all" else (mode,):
                now = perf_counter()
                if kind == "paired":
                    order = ("target", "peer") if repeat % 2 else ("peer", "target")
                    pair = await asyncio.gather(
                        _send(client, endpoint, bodies[order[0]][0], timeout_s, now),
                        _send(client, endpoint, bodies[order[1]][0], timeout_s, now + delay_s),
                    )
                    results = dict(zip(order, pair, strict=True))
                else:
                    order = ("target",) if kind == "solo" else ("peer", "target")
                    results = {
                        role: await _send(client, endpoint, bodies[role][0], timeout_s, now)
                        for role in order
                    }
                origin = min(span[0] for _, span in results.values())
                overlap = None
                if "peer" in results:
                    t, p = results["target"][1], results["peer"][1]
                    overlap = max(0.0, min(t[1], p[1]) - max(t[0], p[0]))
                current = results["target"][0]
                if repeat == 1 and kind == "solo" and not current.error:
                    reference = current
                comparable = reference is not None and not current.error
                difference = _difference(reference, current) if comparable else None
                yield {
                    "protocol": "peer-probe-v1",
                    "repeat": repeat,
                    "mode": kind,
                    "seed": seed,
                    "lead": order[0],
                    "timeout_s": timeout_s,
                    "delay_s": delay_s if kind == "paired" else None,
                    "overlap_s": overlap,
                    "peer": None,
                    **{
                        role: _summary(result, span, origin, bodies[role][1])
                        for role, (result, span) in results.items()
                    },
                    "matches_first_solo": difference is None if comparable else None,
                    "first_difference": difference,
                }


async def _run(args: argparse.Namespace) -> int:
    target = json.loads(args.target.read_bytes())
    peer = json.loads(args.peer.read_bytes()) if args.peer else None
    failed = False
    async for row in probe(
        args.url,
        target,
        seed=args.seed,
        peer=peer,
        mode=args.mode,
        repeats=args.repeats,
        delay_s=args.delay_s,
        timeout_s=args.timeout_s,
    ):
        print(json.dumps(row), flush=True)
        if row["target"]["error"] or (row["peer"] and row["peer"]["error"]):
            failed = True
    return int(failed)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # argparse normally echoes invalid argument values, including private paths.
        super().error("Invalid local endpoint, probe settings or private request file.")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument(
        "--url", required=True, help="numeric LAN or loopback API base ending in /v1"
    )
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--peer", type=Path, help="required for every mode except solo")
    parser.add_argument(
        "--mode",
        choices=(*_MODES, "all"),
        default="solo",
        help="all runs solo, paired, serial in each repeat",
    )
    parser.add_argument("--seed", type=int, required=True, help="requested seed, 0 to 2147483647")
    parser.add_argument("--repeats", type=int, default=4, help="number of repeats")
    parser.add_argument(
        "--delay-s", type=float, default=0.1, help="paired start spacing in seconds"
    )
    parser.add_argument("--timeout-s", type=float, default=600, help="per-request deadline")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except (OSError, ValueError, TypeError, RecursionError, httpx.InvalidURL):
        parser.error("Invalid input.")


if __name__ == "__main__":
    raise SystemExit(main())
