"""Private protocol diagnostics. Record response bodies, never headers or full URLs."""

import asyncio
import base64
import json
from pathlib import Path
from time import perf_counter

import httpx

from . import config, history
from .domain import Attempt, identifier, safe_alias
from .stream import Response, stream
from .workloads import marker, speed_request


class Capture(httpx.AsyncByteStream):
    def __init__(self, body: httpx.AsyncByteStream, network, rows: list):
        self.body = body
        self.network = network
        self.rows = rows
        self.start = perf_counter()

    async def __aiter__(self):
        size = 0
        async for part in self.body:
            size += len(part)
            if size > 2**20:
                raise ValueError("recording size")
            stamp = getattr(self.network, "last_read_at", None) or perf_counter()
            self.rows.append([max(0.0, stamp - self.start), base64.b64encode(part).decode()])
            yield part

    async def aclose(self):
        await self.body.aclose()


def observed(response: Response):
    return {
        "error": response.error,
        "finish": response.finish,
        "tools": len(response.calls),
        "visible": bool(response.text),
        "reasoning": bool(response.reasoning),
        "input": response.metrics.get("input_tokens"),
        "output": response.metrics.get("output_tokens"),
    }


async def record(root: Path, profile: str, kind: str) -> Path:
    name, p = config.load_profile(root, profile, None, None)
    if p.openrouter:
        raise ValueError("hosted recording unavailable")
    if kind not in ("text", "reasoning", "tool"):
        raise ValueError("unsupported probe")
    async with config.client(60) as client:
        evidence = await config.discover(client, p)
        rows = []
        metadata = {
            "version": 1,
            "id": identifier(),
            "profile": name,
            "engine": p.engine,
            "model": safe_alias(p.model),
            "kind": kind,
            "evidence": evidence,
            "machine": config.machine(),
            "chunks": rows,
        }

        async def hook(response: httpx.Response):
            metadata["status"] = response.status_code
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("compressed recording")
            if response.is_success:
                assert isinstance(response.stream, httpx.AsyncByteStream)
                response.stream = Capture(
                    response.stream, response.extensions.get("network_stream"), rows
                )

        client.event_hooks["response"].append(hook)
        client.headers["accept-encoding"] = "identity"
        a = Attempt(case="tool" if kind == "tool" else "short", target=512, cap=256)
        body = speed_request(a, marker(a.key))
        body.update(model=p.model, stream=True, stream_options={"include_usage": True})
        if kind == "reasoning":
            kwargs: dict = {"enable_thinking": True}
            body["chat_template_kwargs"] = kwargs
            if p.reasoning not in ("off", "template"):
                kwargs["reasoning_effort"] = p.reasoning
        async with asyncio.timeout(90):
            response = await stream(client, p.url + "/chat/completions", body)
        if "status" not in metadata or response.error in (
            "timeout",
            "transport_error",
            "model_mismatch",
            "disconnect",
        ):
            raise ValueError("unreplayable transport error")
        metadata["expected"] = observed(response)
        path = root / ".local/recordings" / (metadata["id"] + ".json")
        history.atomic(path, json.dumps(metadata) + "\n", create=True)
        return path


async def replay(path: Path) -> dict:
    raw = json.loads(path.read_text())
    if raw["version"] != 1:
        raise ValueError("unsupported recording")

    class Playback(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _, data in raw["chunks"]:
                yield base64.b64decode(data, validate=True)

    async def handle(req):
        return httpx.Response(raw["status"], stream=Playback())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        result = await stream(client, "http://replay.invalid/v1/chat/completions", {})
    actual = observed(result)
    if actual != raw["expected"]:
        raise ValueError("parser result changed")
    return actual
