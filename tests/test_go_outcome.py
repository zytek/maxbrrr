import asyncio
import json
from pathlib import Path

import pytest

from spark_eval import sandbox, tasks, verification

TASK = Path(__file__).parents[1] / "fixtures/repairs/go-cancellation-fix"


@pytest.mark.parametrize(
    ("events", "reason"),
    [
        ([{"Action": "fail", "Test": "TestRegression", "Elapsed": 1.1}], "failed"),
        ([{"Action": "fail", "Test": "TestRegression", "Elapsed": 3}], "inconclusive"),
        (
            [
                {"Action": "fail", "Test": "TestRegression", "Elapsed": 1.9},
                {"Output": "panic: test timed out after 2s"},
            ],
            "timeout",
        ),
        ([{"Output": "fatal error: private"}], "panic"),
        ([{"Action": "build-fail"}], "build_failed"),
        ([{"Action": "skip", "Test": "TestRegression"}], "skipped"),
        ([{"Action": "pass", "Test": "TestRegression"}], "suite_failed"),
        ([{"Action": "pass", "Test": "TestOther"}], "not_run"),
    ],
)
def test_go_outcomes(events, reason):
    data = b"\xff\n[]\n" + b"\n".join(json.dumps(e).encode() for e in events)
    assert verification._go_outcome(1, data) == reason


@pytest.mark.parametrize(
    ("fixed", "original", "accepted", "reason"),
    [
        ("passed", "failed", True, "red_green"),
        ("passed", "timeout", False, "original_timeout"),
        ("passed", "passed", False, "original_passed"),
        ("build_failed", "failed", False, "fixed_build_failed"),
        (None, None, False, "missing"),
    ],
)
def test_observation_preserves_checks(tmp_path, monkeypatch, fixed, original, accepted, reason):
    a = tasks.plan(TASK)
    checks = dict.fromkeys(json.loads((TASK / "task.json").read_text())["checks"], True)
    checks["regression_test"] = accepted

    async def verify(work, grader, *, regression):
        if fixed:
            regression.update(fixed=fixed, original=original)
        return sandbox.Result(int(not accepted), json.dumps({"checks": checks}).encode(), b"")

    monkeypatch.setattr(verification, "verify", verify)
    files = {"regression_test.go": "test"} if fixed else {}
    asyncio.run(tasks.grade(TASK, files, a, tmp_path))
    assert a.checks == checks
    assert a.outcomes["go_regression_v1"] == reason
    assert a.status == ("pass" if accepted else "fail")
