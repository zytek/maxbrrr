"""Cross-check private OpenRouter streams against the legacy decoder offline."""

import argparse
import asyncio
import json
import time
from pathlib import Path

import httpx

from maxbrrr import openrouter
from maxbrrr.stream import stream

ROUTE = openrouter.Route(
    tag="featherless/bf16",
    canonical="qwen/qwen4-35b-a3b-20261203",
    provider="Featherless",
    quantization="bf16",
)


async def replay(path, times):
    request = json.loads(path.with_suffix(".request").read_bytes())
    raw = path.with_suffix(".stream").read_bytes()
    record = json.loads(path.read_bytes())
    answer = path.with_suffix(".answer")
    expected = answer.read_text() if answer.exists() else None
    status = record["Grade"]["Status"]

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(0, len(raw), 65536):
                yield raw[i : i + 65536]

    def serve(_):
        return httpx.Response(200, stream=Body())

    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        for i in range(times):
            receipt = openrouter.Receipt(ROUTE)
            start = time.perf_counter()
            result = await stream(
                client, "https://offline.invalid/v1/chat/completions", request, receipt=receipt
            )
            elapsed = time.perf_counter() - start
            usage = record["Usage"]
            matched = (
                result.error is None
                and receipt.provider_seen
                and receipt.model_seen
                and result.finish == ("length" if status == "length" else "stop")
                and (expected is None or expected == result.text)
                and usage is not None
                and receipt.cost == usage["cost"]
                and usage["completion_tokens"] == result.metrics["output_tokens"]
                and usage["prompt_tokens"] == result.metrics["input_tokens"]
            )
            print(json.dumps([path.stem, i, elapsed, matched, result.error, result.finish]))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--times", type=int, default=1)
    args = parser.parse_args()
    for path in sorted(args.directory.glob("*.json")):
        if json.loads(path.read_bytes())["HTTP"] == 200:
            await replay(path, args.times)


if __name__ == "__main__":
    asyncio.run(main())
