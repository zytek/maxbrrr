"""Measure overlapping client HTTP lifetimes across independent async workers."""

from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from time import perf_counter

import httpx

Span = tuple[float, float]
_active: ContextVar[list[Span] | None] = ContextVar("inference_intervals", default=None)


@contextmanager
def observe(spans: list[Span]):
    token = _active.set(spans)
    try:
        yield
    finally:
        _active.reset(token)


@asynccontextmanager
async def post(client: httpx.AsyncClient, url: str, payload: dict):
    spans = _active.get()
    start = perf_counter()
    try:
        async with client.stream("POST", url, json=payload) as response:
            yield response
    finally:
        if spans is not None:
            spans.append((start, perf_counter()))
