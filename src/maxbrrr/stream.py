"""One OpenAI Chat Completions stream. Only metrics, finish and error are safe to publish."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from itertools import pairwise
from sys import float_info
from time import perf_counter

import httpx

from . import intervals, openrouter, phases

_FINISH = {"stop", "length", "tool_calls", "function_call", "content_filter", "abort", "error"}


@dataclass
class Response:
    text: str = ""
    reasoning: str = ""
    calls: list[dict] = field(default_factory=list)
    finish: str | None = None
    error: str | None = None
    metrics: dict[str, int | float | None] = field(default_factory=dict)


async def _events(
    blocks: AsyncIterator[bytes], start: float, network: object = None
) -> AsyncIterator[tuple[str, float, bool]]:
    """Timestamp reads before parsing. All events in the same read share an arrival."""
    line = bytearray()
    data: list[str] = []
    after_cr = False
    async for block in blocks:
        # A single read can yield hundreds of HTTP chunks, all with the same
        # arrival. Without the transport clock only descriptive rates are safe.
        stamp = getattr(network, "last_read_at", None)
        now = perf_counter()
        if type(stamp) is float and start <= stamp <= now:
            arrival, timed = stamp - start, True
        else:
            arrival, timed = now - start, False
        # bytes.splitlines handles CR, LF and CRLF, including UTF-8 split across reads.
        for part in block.splitlines(keepends=True):
            if after_cr and part == b"\n":
                after_cr = False
                continue
            after_cr = part.endswith(b"\r")
            line.extend(part)
            if not part.endswith((b"\n", b"\r")):
                continue
            value = line.decode("utf-8-sig").rstrip("\r\n")
            line.clear()
            if value.startswith("data:"):
                data.append(value[5:].removeprefix(" "))
            elif not value and data:
                yield "\n".join(data), arrival, timed
                data.clear()
            elif value.startswith("event:") and value[6:].strip() == "error":
                raise _Failure("server_error")


class _Failure(Exception):
    """Fixed local failure categories. Never include a remote error body."""


def _object(value: object) -> dict:
    if not isinstance(value, dict):
        raise TypeError
    return value


def _optional_object(value: object) -> dict:
    return {} if value is None else _object(value)


def _fragment(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError
    return value


def _reasoning(delta: dict) -> str:
    """Coalesce matching representations of one reasoning delta in wire order."""
    plain = _fragment(delta.get("reasoning"))
    alternate = _fragment(delta.get("reasoning_content"))
    if plain and alternate and plain != alternate:
        raise ValueError
    text = plain or alternate
    details = delta.get("reasoning_details")
    if details is None:
        return text
    if not isinstance(details, list):
        raise TypeError
    fragments = []
    for part in details:
        if (
            _object(part).get("type") != "reasoning.text"
            or set(part) - {"type", "text", "format", "index"}
            or not isinstance(part.get("text"), str)
            or not isinstance(part.get("format", ""), str)
            or type(part.get("index", 0)) is not int
            or part.get("index", 0) < 0
        ):
            raise ValueError
        fragments.append(part["text"])
    detailed = "".join(fragments)
    if text and detailed and text != detailed:
        raise ValueError
    return text or detailed


def _counter(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 0 <= value < 2**63:
        raise _Failure("invalid_usage")
    return value


def _counters(event: dict) -> dict[str, int | None]:
    usage = _optional_object(event.get("usage"))
    prompt = _optional_object(usage.get("prompt_tokens_details"))
    completion = _optional_object(usage.get("completion_tokens_details"))
    timing = _optional_object(event.get("timings"))
    counts = {
        "input_tokens": _counter(usage.get("prompt_tokens")),
        "output_tokens": _counter(usage.get("completion_tokens")),
        "cached_tokens": _counter(prompt.get("cached_tokens")),
        "reasoning_tokens": _counter(completion.get("reasoning_tokens")),
        "accepted_prediction_tokens": _counter(completion.get("accepted_prediction_tokens")),
        "rejected_prediction_tokens": _counter(completion.get("rejected_prediction_tokens")),
        "draft_tokens": _counter(timing.get("draft_n")),
        "accepted_draft_tokens": _counter(timing.get("draft_n_accepted")),
    }
    reasoning = _counter(usage.get("reasoning_tokens"))
    if reasoning is not None:
        if counts["reasoning_tokens"] not in (None, reasoning):
            raise _Failure("invalid_usage")
        counts["reasoning_tokens"] = reasoning
    return counts


def _merge_call(call: dict, delta: dict) -> tuple[bool, bool]:
    """Track generated payload and changes to actionable fields separately."""
    function = _optional_object(delta.get("function"))
    name = _fragment(function.get("name"))
    arguments = _fragment(function.get("arguments"))
    changed = bool(name or arguments.strip())
    for key in ("id", "type"):
        value = _fragment(delta.get(key))
        if value:
            if key in call and call[key] != value:
                raise ValueError
            changed |= key not in call
            call[key] = value
    call["function"]["name"] += name
    call["function"]["arguments"] += arguments
    return bool(name or arguments), changed


def _actionable(call: dict) -> bool:
    function = call["function"]
    try:
        args = json.loads(function["arguments"])
    except (ValueError, RecursionError):
        return False
    return (
        bool(call.get("id"))
        and call.get("type") == "function"
        and bool(function["name"])
        and isinstance(args, dict)
    )


class _Stream:
    def __init__(self, receipt: openrouter.Receipt | None = None) -> None:
        self.receipt = receipt
        self.usage_trailer = False
        self.result = Response()
        self.phase = phases.Payload()
        self.times: list[float] = []
        self.calls: dict[int, dict] = {}
        self.call_times: dict[int, float] = {}
        self.counts = _counters({})
        self.observed_at: dict[str, int] = {}
        self.aligned = True
        self.server_count = 0
        self.server_consistent = True
        self.server_tps: int | float | None = None

    def delta(self, delta: dict, arrival: float) -> bool:
        content = _fragment(delta.get("content"))
        reasoning = _reasoning(delta)
        if content:
            self.result.metrics.setdefault("visible_s", arrival)
            self.result.text += content
        if reasoning:
            self.result.metrics.setdefault("reasoning_s", arrival)
            self.result.reasoning += reasoning
        tools = delta.get("tool_calls")
        if tools is not None and not isinstance(tools, list):
            raise ValueError
        payload = bool(content or reasoning)
        has_call = False
        for tool in tools or []:
            index = _object(tool).get("index", 0)
            if type(index) is not int or index < 0:
                raise ValueError
            call = self.calls.setdefault(index, {"function": {"name": "", "arguments": ""}})
            generated, changed = _merge_call(call, tool)
            if changed:
                self.call_times[index] = arrival
            payload |= generated
            has_call |= generated
        if payload:
            self.phase.add(arrival, bool(reasoning), bool(content), has_call)
        return payload

    def usage(self, event: dict, payload: bool) -> None:
        """Check cumulative snapshots. Never sum them or reuse stale output counters."""
        counts = _counters(event)
        n = len(self.times)
        for key, current in counts.items():
            if current is None:
                continue
            previous = self.counts[key]
            if previous is not None and (
                current < previous
                or (key in ("input_tokens", "cached_tokens") and current != previous)
            ):
                raise _Failure("invalid_usage")
            self.counts[key] = current
            self.observed_at[key] = n

        for part, whole in (
            ("cached_tokens", "input_tokens"),
            ("reasoning_tokens", "output_tokens"),
            ("accepted_draft_tokens", "draft_tokens"),
        ):
            a, b = self.counts[part], self.counts[whole]
            if (
                a is not None
                and b is not None
                and self.observed_at[part] <= self.observed_at[whole]
                and a > b
            ):
                raise _Failure("invalid_usage")
        total = _counter((event.get("usage") or {}).get("total_tokens"))
        inputs, outputs = self.counts["input_tokens"], counts["output_tokens"]
        if (
            total is not None
            and inputs is not None
            and outputs is not None
            and total != inputs + outputs
        ):
            raise _Failure("invalid_usage")
        # A conflicting intermediate boundary can reveal a batch even if the final
        # count happens to equal the number of events.
        timing = event.get("timings") or {}
        predicted = timing.get("predicted_n")
        if outputs not in (None, n) or predicted not in (None, n):
            self.aligned = False
        # NInfer reports an independent server clock. Keep it even for batched
        # delivery, but never borrow an earlier rate for a later payload.
        if payload or timing:
            self.server_tps = None
        if predicted is not None:
            if (
                type(predicted) is not int
                or predicted < self.server_count
                or outputs not in (None, predicted)
            ):
                self.server_consistent = self.aligned = False
            else:
                self.server_count = predicted
                rate = timing.get("predicted_per_second")
                if (type(rate) is int or type(rate) is float) and 0 < rate <= float_info.max:
                    self.server_tps = rate
        if payload:
            if n == 1:
                self.result.metrics["first_payload_tokens"] = outputs
            self.result.metrics["last_payload_tokens"] = outputs

    def event(self, event: dict, arrival: float, model: str | None) -> None:
        if event.get("error") is not None:
            raise _Failure("server_error")
        if self.receipt and model:
            if error := self.receipt.observe(event, model):
                raise _Failure(error)
        elif model and event.get("model") not in (None, model):
            raise _Failure("model_mismatch")
        choices = event.get("choices", [])
        if not isinstance(choices, list) or len(choices) > 1:
            raise ValueError
        payload = False
        if choices:
            choice = _object(choices[0])
            if choice.get("index", 0) != 0:
                raise ValueError
            finish = _fragment(choice.get("finish_reason"))
            if self.result.finish is not None:
                # OpenRouter can repeat the finish on its final accounting chunk.
                # It must carry no generated data and must not extend payload time.
                delta = _optional_object(choice.get("delta"))
                if (
                    not self.receipt
                    or self.usage_trailer
                    or finish != self.result.finish
                    or not isinstance(event.get("usage"), dict)
                    or not event["usage"]
                    or set(delta) - {"role", "content"}
                    or delta.get("role") not in (None, "assistant")
                    or delta.get("content") not in (None, "")
                ):
                    raise ValueError
                self.usage_trailer = True
                self.usage(event, False)
                return
            if choice.get("delta") is None and not finish:
                raise ValueError
            payload = self.delta(_optional_object(choice.get("delta")), arrival)
            if payload:
                self.times.append(arrival)
            if finish:
                self.result.finish = finish if finish in _FINISH else "other"
                if finish in {"abort", "error"}:
                    raise _Failure("server_error")
        elif "usage" not in event and "prompt_progress" not in event:
            raise ValueError
        self.usage(event, payload)

    def discard_stale_counts(self):
        for key, position in self.observed_at.items():
            if position < len(self.times) and key not in ("input_tokens", "cached_tokens"):
                self.counts[key] = None

    def complete(self, elapsed: float) -> Response:
        result = self.result
        result.calls = [self.calls[i] for i in sorted(self.calls)]
        arrivals = len(set(self.times))
        first = self.times[0] if self.times else None
        last = self.times[-1] if self.times else None
        gaps = (b - a for a, b in pairwise(self.times))
        self.discard_stale_counts()
        total = self.counts["output_tokens"]
        span = last - first if first is not None and last is not None else 0
        estimate = None
        e2e = None
        server = None
        if not result.error and total is not None:
            if self.server_consistent and self.server_count == total and total >= 2:
                server = self.server_tps
            if total >= 2 and span > 0:
                estimate = (total - 1) / span
            if elapsed > 0:
                e2e = total / elapsed
        # One distinct transport read per non-empty event, corroborated by the
        # authoritative final count and every available intermediate counter.
        aligned = self.aligned and total == len(self.times) == arrivals
        if not result.error and result.finish and result.finish != "client_cancel":
            result.metrics.update(phases.aggregate([self.phase]))
        result.metrics.update(self.counts)
        result.metrics.update(
            elapsed_s=elapsed,
            ttft_s=first,
            last_payload_s=last,
            max_gap_s=max(gaps, default=None),
            payload_events=len(self.times),
            payload_arrivals=arrivals,
            tool_s=min(
                (t for i, t in self.call_times.items() if _actionable(self.calls[i])), default=None
            ),
            decode_tps=estimate if aligned else None,
            estimated_tps=estimate,
            server_tps=server,
            e2e_tps=e2e,
        )
        for key in (
            "reasoning_s",
            "visible_s",
            "first_payload_tokens",
            "last_payload_tokens",
            "http_status",
        ):
            result.metrics.setdefault(key, None)
        return result


async def stream(
    client: httpx.AsyncClient,
    url: str,
    payload: dict,
    *,
    cancel_after_payload: bool = False,
    receipt: openrouter.Receipt | None = None,
) -> Response:
    """POST one streaming request. Propagate cancellation to the run coordinator.

    Use the server's cumulative completion_tokens, including any reasoning tokens,
    as the sole source of output length. An estimate is descriptive unless all
    nonempty payloads arrive separately and their count agrees with usage.
    Timestamp the first complete tool JSON object. The caller validates its schema.
    """
    state = _Stream(receipt)
    start = perf_counter()
    try:
        async with intervals.post(client, url, payload) as response:
            state.result.metrics["http_status"] = response.status_code
            if not response.is_success:
                raise _Failure("http_error")
            if response.headers.get("content-type", "").startswith("application/json"):
                raise _Failure("malformed")
            async for data, arrival, timed in _events(
                response.aiter_bytes(), start, response.extensions.get("network_stream")
            ):
                if not timed:
                    state.aligned = False
                if data.strip() == "[DONE]":
                    if not state.result.finish:
                        raise ValueError
                    break
                state.event(_object(json.loads(data)), arrival, payload.get("model"))
                if cancel_after_payload and state.times and not state.result.finish:
                    # Only the client close is observable. The server may continue generating.
                    state.result.finish = "client_cancel"
                    break
            else:
                raise _Failure("disconnect")
    except _Failure as exc:
        state.result.error = str(exc)
    except (httpx.TimeoutException, TimeoutError):
        state.result.error = "timeout"
    except (httpx.ReadError, httpx.RemoteProtocolError):
        state.result.error = "disconnect"
    except (httpx.HTTPError, httpx.InvalidURL, OSError):
        state.result.error = "transport_error"
    except (ValueError, TypeError, RecursionError):
        state.result.error = "malformed"
    return state.complete(perf_counter() - start)
