import json
from pathlib import Path

from grader import report, run

source = {"history.py": Path("history.py").read_bytes()}
public = {**source, "test_history.py": Path("test_history.py").read_bytes()}
driver = """
import json
import sys
from history import Attempt, compare

a, b = json.load(sys.stdin)
sys.stdout.write(compare([(Attempt(**a), Attempt(**b))]))
"""

baseline = {
    "input_tokens": 1000,
    "output_tokens": 512,
    "ttft_s": 0.25,
    "visible_s": 0.3,
    "tool_s": 0.4,
    "elapsed_s": 5,
    "decode_tps": 100,
    "e2e_tps": 90,
}
candidate = {
    "input_tokens": 1000,
    "output_tokens": 512,
    "ttft_s": 0.3,
    "visible_s": 0.45,
    "tool_s": 0.5,
    "elapsed_s": 6,
    "decode_tps": 90,
    "e2e_tps": 99,
}
first = {"input_tokens": "+0.0%", "ttft_s": "+20.0% warning", "visible_s": "+50.0%"}


def check(changes, flags, *, metrics=None, left=(), right=(), finish="stop"):
    """Request only the report from an isolated job. Keep expected deltas here."""
    actual = candidate | (metrics or {})
    a = {"key": "short.1", "metrics": baseline, "flags": left}
    b = {"key": "short.1", "metrics": actual, "flags": right, "finish": finish}
    expected = []
    if finish != "stop":
        expected.append(f"| short.1 | pass → pass | finish | stop | {finish} | — |")
    for key, old in baseline.items():
        new = actual[key] if actual[key] is not None else "—"
        change = changes.get(key, "—")
        expected.append(f"| short.1 | pass → pass | {key} | {old} | {new} | {change} |")
    if flags:
        expected.append(f"| short.1 | flags | {flags} | — | — | — |")
    return run(source, "python3", "-c", driver, stdin=json.dumps([a, b]).encode()) == (
        0,
        ("\n".join(expected) + "\n").encode(),
    )


report(
    existing_tests=run(
        public,
        "python3",
        "-c",
        "import unittest; r = unittest.main(module='test_history', exit=False).result; "
        "print('passed' if r.wasSuccessful() and r.testsRun == 2 else 'failed')",
    )
    == (0, b"passed\n"),
    early_stop=check(
        first | {"output_tokens": "-99.8%"},
        "output_tokens_changed",
        metrics={"output_tokens": 1, "elapsed_s": 0.1},
    ),
    finish_changed=check(
        first | {"output_tokens": "-99.8%"},
        "output_tokens_changed, stop_changed",
        metrics={"output_tokens": 1, "elapsed_s": 0.1},
        finish="length",
    )
    and check(first | {"output_tokens": "+0.0%"}, "stop_changed", finish="length"),
    missing_output=check(
        first,
        "missing_usage, output_tokens_missing",
        metrics={"output_tokens": None, "decode_tps": None, "e2e_tps": None},
        right=["missing_usage"],
    ),
    input_mismatch=check({}, "input_tokens_changed", metrics={"input_tokens": 1112})
    and check({}, "input_tokens_missing", metrics={"input_tokens": 0}),
    workload_flags=check({}, "off_target, workload_changed", left=["off_target"])
    and check({}, "failed_prefix, workload_changed", right=["failed_prefix"]),
    reuse_evidence=check({}, "cache_unknown, reuse_evidence_changed", right=["cache_unknown"])
    and check({}, "no_reuse, reuse_evidence_changed", left=["no_reuse"]),
    compatible_pair=check(
        dict(
            first,
            input_tokens="-10.0%",
            output_tokens="+0.0%",
            elapsed_s="+20.0% candidate",
            tool_s="+25.0%",
            e2e_tps="+10.0%",
        ),
        "no_reuse",
        metrics={"input_tokens": 900, "reasoning_tokens": 2},
        left=["no_reuse"],
        right=["no_reuse"],
    ),
)
