"""Go regression v2. Shared by the isolated verifier and private job observer."""

import json
import re
from datetime import datetime

# Go's JSON Elapsed field can omit parallel descendants. The parent's run and
# terminal events enclose them, independently of compilation and package setup.
DEADLINE_NS = 2_000_000_000
WATCHDOG = "7s"
_STAMP = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(Z|[+-]\d\d:\d\d)")


def _ns(value: object) -> int:
    stamp = _STAMP.fullmatch(value) if isinstance(value, str) else None
    if not stamp:
        raise ValueError("invalid test timestamp")
    base = datetime.fromisoformat(stamp[1] + stamp[3])
    return int(base.timestamp()) * 1_000_000_000 + int((stamp[2] or "").ljust(9, "0"))


def regression_result(code: int, output: bytes) -> tuple[str, int | None]:
    """Accept an assertion only after seeing the complete original test run."""
    start = end = None
    terminal = None
    invalid = panic = timeout = build = False
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            invalid = True
            continue
        if not isinstance(event, dict):
            invalid = True
            continue
        text = event.get("Output")
        if isinstance(text, str):
            timeout |= text.startswith("panic: test timed out")
            panic |= text.startswith(("panic:", "fatal error:"))
        action = event.get("Action")
        if event.get("FailedBuild") or action == "build-fail":
            build = True
        if event.get("Test") != "TestRegression":
            continue
        try:
            if action == "run":
                if start is not None or terminal is not None:
                    invalid = True
                start = _ns(event.get("Time"))
            elif action in ("pass", "fail", "skip"):
                if start is None or terminal is not None:
                    invalid = True
                end = _ns(event.get("Time"))
                terminal = action
        except (ValueError, OverflowError, OSError):
            invalid = True
    if timeout:
        return "timeout", None
    if panic:
        return "panic", None
    if build:
        return "build_failed", None
    if invalid:
        return "inconclusive", None
    if start is None:
        return "not_run", None
    if end is None or end < start:
        return "inconclusive", None
    span = end - start
    if terminal == "pass":
        return ("passed" if code == 0 else "suite_failed"), span
    if terminal == "skip":
        return "skipped", span
    if code != 1:
        return "inconclusive", span
    return ("failed" if span <= DEADLINE_NS else "late"), span
