"""Fixed Pi request treatments. No extensions, model-supplied schemas or hidden facts."""

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from .analysis_tasks import _Review, _unique
from .domain import Run, digest

VARIANTS = ("stock", "numbered", "schema", "example")
_EXAMPLE = (
    "\n\nExamples of complete JSON responses for an unrelated file. Use only evidence "
    'from your own review.\n{"verdict":"clean","findings":[]}\n'
    '{"verdict":"defects","findings":[{"file":"sample.txt","line":2,'
    '"evidence":"return 7","trigger":"sample","expected":"8","actual":"7"}]}'
)

_current = ContextVar("harness", default="stock")
_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "review", "strict": True, "schema": _Review.model_json_schema()},
}
_TRAILER = re.compile(
    r"\n\n\[(?:\d+ more lines? in file|Showing lines \d+-\d+ of \d+(?: \([^\n]* limit\))?)"
    r"\. Use offset=(\d+) to continue\.\]\Z"
)
_ERROR = re.compile(
    r"^(?:E[A-Z]+: |Error: |Offset \d+ is beyond end of file|\[Line \d+ |"
    r"\[Image|Read image file|Tool execution aborted)"
)


def fingerprint(name: str) -> str:
    if name not in VARIANTS:
        raise ValueError("unsupported harness")
    return digest(
        ["pi-wire-v1", name, Path(__file__).read_text(), _FORMAT if name == "schema" else None]
    )


@contextmanager
def activate(name: str):
    if name not in VARIANTS:
        raise ValueError("unsupported harness")
    token = _current.set(name)
    try:
        yield
    finally:
        _current.reset(token)


def _number(text: str, offset: int) -> str | None:
    """Only number Pi text results. Keep pagination metadata outside the numbered source."""
    if not text or _ERROR.match(text):
        return None
    trailer = _TRAILER.search(text)
    source = text[: trailer.start()] if trailer else text
    if not source or source.count("\n") > 2000:
        return None
    lines = source.split("\n")
    if trailer:
        if str(offset + len(lines)) != trailer[1]:
            return None
        suffix = trailer[0]
    elif text.endswith("\n"):
        lines.pop()
        suffix = "\n"
    else:
        suffix = ""
    return "\n".join(f"{n} | {line}" for n, line in enumerate(lines, offset)) + suffix


def _offset(call: dict) -> int | None:
    try:
        args = json.loads(call["arguments"], object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None
    if not isinstance(args, dict) or not isinstance(args.get("path"), str):
        return None
    n = args.get("offset", 1)
    return n if type(n) is int and 1 <= n < 2**53 else None


@dataclass
class Treatment:
    """One task's counters. A new transcript is validated and rebuilt on every turn."""

    review: bool = False
    name: str = field(default_factory=_current.get)
    offered: int = 0
    validated: int = 0
    labeled: set[str] = field(default_factory=set)
    skipped: set[str] = field(default_factory=set)

    def apply(self, request: dict) -> bool:
        if self.name == "stock" or not request.get("tools"):
            return False  # Tool-free compactions always keep their original contract.
        if self.name in ("schema", "example"):
            if not self.review:
                return False
            if self.name == "schema":
                request["response_format"] = _FORMAT
            else:
                user = next((m for m in request["messages"] if m["role"] == "user"), None)
                if user is None:
                    return False
                text = user.get("content")
                if isinstance(text, str):
                    user["content"] = text + _EXAMPLE
                elif isinstance(text, list) and text and text[-1].get("type") == "text":
                    text[-1]["text"] += _EXAMPLE
                else:
                    return False
        else:
            changed = False
            reads: dict[str, int | None] = {}
            for msg in request["messages"]:
                if msg["role"] == "assistant":
                    reads.clear()
                    seen = set()
                    for call in msg.get("tool_calls", []):
                        key = call["id"]
                        if key in seen:
                            reads.pop(key, None)
                        elif key and call["function"]["name"] == "read":
                            reads[key] = _offset(call["function"])
                        seen.add(key)
                elif msg["role"] == "tool" and (key := msg.get("tool_call_id")) in reads:
                    offset = reads.pop(key)
                    text = msg.get("content")
                    if (
                        offset
                        and msg.get("name", "read") == "read"
                        and isinstance(text, str)
                        and (labeled := _number(text, offset))
                    ):
                        msg["content"] = labeled
                        changed = True
                        self.labeled.add(key)
                    else:
                        self.skipped.add(key)
                elif msg["role"] != "tool":
                    reads.clear()
            if not changed:
                return False
        self.offered += 1
        return True

    def metrics(self, text: str, finish: str | None) -> dict[str, int | None]:
        if self.name == "stock":
            return {}
        counts: dict[str, int | None] = {
            "harness_eligible": int(self.name == "numbered" or self.review),
            "harness_offered": self.offered,
            "harness_validated": self.validated,
        }
        if self.name == "numbered":
            counts.update(numbered_reads=len(self.labeled), skipped_reads=len(self.skipped))
        elif self.review:
            counts["schema_valid"] = None
            if self.validated and finish == "stop":
                try:
                    _Review.model_validate(json.loads(text, object_pairs_hook=_unique))
                except (ValueError, RecursionError):
                    counts["schema_valid"] = 0
                else:
                    counts["schema_valid"] = 1
        return counts


def report(r: Run) -> list[str]:
    name = r.settings.get("harness")
    if name not in ("numbered", "schema", "example"):
        return []

    def jobs(key):
        return sum(bool(a.metrics.get(key)) for a in r.attempts)

    detail = (
        f"Unique labeled reads {sum(a.metrics.get('numbered_reads') or 0 for a in r.attempts)}"
        if name == "numbered"
        else f"Valid final shapes {jobs('schema_valid')}/{sum(a.metrics.get('schema_valid') is not None for a in r.attempts)} observed"
    )
    return [
        "",
        f"## Pi harness · {name}",
        "",
        (
            f"Assigned {len(r.attempts)} jobs · eligible {jobs('harness_eligible')} · "
            f"modified request prepared {jobs('harness_offered')} · valid stream returned {jobs('harness_validated')}."
        ),
        "",
        detail
        + ". Stream validation cannot establish server enforcement. Strict task grading is unchanged.",
    ]
