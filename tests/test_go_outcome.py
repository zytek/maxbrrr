import asyncio
import json
from pathlib import Path

import pytest

from spark_eval import go_timing, sandbox, tasks, verification

TASK = Path(__file__).parents[1] / "fixtures/repairs/go-cancellation-fix"


def events(*entries):
    return b"\n".join(json.dumps(e).encode() for e in entries)


START = {"Action": "run", "Test": "TestRegression", "Time": "2026-01-01T10:00:00Z"}
END = {"Action": "fail", "Test": "TestRegression", "Elapsed": 0, "Time": "2026-01-01T10:00:02Z"}


@pytest.mark.parametrize(
    ("offset", "reason", "span"),
    [
        ("01.99", "failed", 1990000000),
        ("02", "failed", 2000000000),
        ("02.000000001", "late", 2000000001),
        ("04.1", "late", 4100000000),
    ],
)
def test_parent_clock_includes_parallel_children(offset, reason, span):
    stop = dict(END, Time=f"2026-01-01T11:00:{offset}+01:00")
    child = dict(END, Test="TestRegression/child", Elapsed=0.1)
    assert go_timing.regression_result(1, events(START, child, stop)) == (reason, span)


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([START, END, {"Output": "panic: test timed out after 7s"}], "timeout"),
        ([START, END, {"Output": "fatal error: private"}], "panic"),
        ([{"Action": "build-fail"}], "build_failed"),
        ([START, dict(END, Action="skip")], "skipped"),
        ([START, dict(END, Action="pass")], "suite_failed"),
        ([{"Action": "pass", "Test": "TestOther"}], "not_run"),
        ([END], "inconclusive"),
        ([START], "inconclusive"),
        ([START, END, END], "inconclusive"),
        ([START, dict(END, Time="bad")], "inconclusive"),
        ([START, dict(END, Time="2026-01-01T09:59:59Z")], "inconclusive"),
        ([START, dict(END, Time=None)], "inconclusive"),
    ],
)
def test_go_outcomes(rows, reason):
    assert go_timing.regression_result(1, events(*rows))[0] == reason


def test_bad_stream_or_nonstandard_exit_cannot_pass():
    data = events(START, END)
    assert go_timing.regression_result(1, b"bad\n" + data)[0] == "inconclusive"
    assert go_timing.regression_result(2, data)[0] == "inconclusive"


@pytest.mark.parametrize(
    ("fixed", "original", "accepted", "reason"),
    [
        ("passed", "failed", True, "red_green"),
        ("passed", "timeout", False, "original_timeout"),
        ("passed", "late", False, "original_late"),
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
            regression.update(fixed=fixed, original=original, fixed_ns="120000000")
        return sandbox.Result(int(not accepted), json.dumps({"checks": checks}).encode(), b"")

    monkeypatch.setattr(verification, "verify", verify)
    files = {"regression_test.go": "test"} if fixed else {}
    asyncio.run(tasks.grade(TASK, files, a, tmp_path))
    if fixed:
        assert a.metrics["go_fixed_s_v2"] == 0.12
    assert a.checks == checks
    assert a.outcomes["go_regression_v2"] == reason
    assert a.status == ("pass" if accepted else "fail")


def test_december_go_revision_is_archive_only():
    from spark_eval import assessment

    old = "115ff54281d642dcef34ac821b39db984287b171de435942f7f18332ccff45ef"
    assert assessment._december_fixture(TASK) == old
    assert tasks.fingerprint(TASK) != old
    other = TASK.parent / "python-pagination-fix"
    assert assessment._december_fixture(other) == tasks.fingerprint(other)
