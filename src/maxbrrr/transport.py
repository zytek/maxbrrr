"""Timestamp HTTP/1.1 network reads before HTTP chunk framing is removed."""

from time import perf_counter

import httpcore
import httpx


class _TimedStream(httpcore.AsyncNetworkStream):
    def __init__(self, stream: httpcore.AsyncNetworkStream):
        self.stream = stream
        self.last_read_at: float | None = None

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        data = await self.stream.read(max_bytes, timeout)
        self.last_read_at = perf_counter()
        return data

    async def start_tls(self, *args, **kwargs) -> "_TimedStream":
        return _TimedStream(await self.stream.start_tls(*args, **kwargs))

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        await self.stream.write(buffer, timeout)

    async def aclose(self) -> None:
        await self.stream.aclose()

    def get_extra_info(self, info: str):
        return self.stream.get_extra_info(info)


class _TimedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, backend: httpcore.AsyncNetworkBackend):
        self.backend = backend

    async def connect_tcp(self, *args, **kwargs) -> _TimedStream:
        return _TimedStream(await self.backend.connect_tcp(*args, **kwargs))


class _Transport(httpx.AsyncHTTPTransport):
    def __init__(self, backend: httpcore.AsyncNetworkBackend):
        # HTTPX 0.28 has no network_backend parameter. Isolate the pool hook here
        # to keep HTTPX's request, streaming, error mapping and cleanup behavior.
        # HTTP/1.1 has only one active response per connection, so last_read_at
        # on response.extensions["network_stream"] belongs to that response.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            network_backend=_TimedBackend(backend),
            http2=False,
            keepalive_expiry=5.0,
        )


def transport(backend: httpcore.AsyncNetworkBackend | None = None) -> httpx.AsyncBaseTransport:
    network = backend if backend is not None else httpcore.AnyIOBackend()
    assert isinstance(network, httpcore.AsyncNetworkBackend)
    return _Transport(network)
