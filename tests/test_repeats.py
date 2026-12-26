"""Repeat schedules and comparisons use only synthetic, explicitly selected records."""

import pytest
from typer.testing import CliRunner

from spark_eval import history, repeats
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run


def sample(key, seed=3, wall=10.0):
    return Run(
        id=key,
        profile="local",
        engine="generic",
        model="demo",
        evaluator="rev",
        settings={"seed": seed, "concurrency": 1, "timing": "pi-json-v1"},
        ended="now",
        protocol="task-v1",
        duration_s=wall,
        attempts=[
            Attempt(
                case="fix",
                fixture="v1",
                cache="fresh",
                cap=10,
                status="pass",
                metrics={"first_useful_s": 1, "elapsed_s": 8},
            )
        ],
    )


def invoke(*args, code=0):
    result = CliRunner().invoke(app, list(args), catch_exceptions=False)
    assert result.exit_code == code, result.output
    return result.output


def test_plan_alternates_and_only_switches_on_a_new_side():
    rows = [
        line.split("\t")
        for line in invoke("repeat", "plan", "--seeded", "both", "--first-seed", "0").splitlines()[
            1:
        ]
    ]
    assert [r[2] for r in rows] == ["A1", "B1", "B1", "A2", "A2", "B2", "B2", "A3", "A3", "B3"]
    for i, (_, _, launch, flags) in enumerate(rows):
        assert flags == f"--change {launch} --seed {i // 2}"
    assert invoke("repeat", "plan", "quick").count("--unseeded") == 2
    assert (
        invoke("repeat", "plan", "targeted", "--count", "12", "--seeded", "a").count("--unseeded")
        == 12
    )
    invoke("repeat", "plan", "targeted", "--count", "9", code=2)
    invoke("repeat", "plan", "--first-seed", str(repeats.MAX_SEED), code=2)


def test_cli_paired_report_keeps_failures_and_slow_cases(tmp_path):
    a1, a2, b1, b2 = sample("a1"), sample("a2", 4, 20), sample("b1"), sample("b2", 4)
    a2.attempts[0].status = "fail"
    a2.attempts[0].metrics = {"elapsed_s": 18}
    for r in [b1, b2]:
        r.profile = "other"
        r.settings["build"] = "next"
    for r in (a1, a2, b1, b2):
        history.finish(tmp_path, r)
    args = ("--root", str(tmp_path), "repeat", "report", "a1", "a2")
    out = invoke(*args, "--against", "b1", "--against", "b2")
    assert "Seed effectiveness and launch boundaries are unverified" in out
    assert "Distinct requested seeds match" in out
    assert "Changed dimensions · build" in out
    assert "Passed 1/2 (50.0%)" in out
    assert "15.00 [10.00–20.00]" in out
    assert "Total wall s per pass 30." in out
    assert "| fix | 1/2 | 0 | 1.00 [1.00–1.00] (1) | 18 |" in out
    assert "Passed 2/2 (100.0%)" in out
    assert "No complete pairing" in invoke(*args, "--against", "b2", "--against", "b1")
    invoke(*args, "--against", "a1", code=2)
    invoke(*args, "--expected", "1", code=2)
    invoke(*args, "unknown", code=2)


def test_missing_steps_and_interrupted_runs_stay_visible():
    a, b = sample("a"), sample("b", 4)
    a.attempts[0].status = "error"
    a.attempts[0].error = "missing_prerequisite"
    b.interrupted = True
    b.attempts[0] = Attempt(case="fix", status="pending")
    b.duration_s = None
    out = repeats.render([[a, b]], expected=3)
    assert "Unresolved 3" in out
    assert "Blocked by prerequisite 1 · Missing runs 1 · Missing attempts from those runs 1" in out
    assert "| fix | 0/3 | 3 |" in out
    assert "Total wall s per pass —" in out
    assert "incomplete, missing time" in out


def test_unseeded_asymmetric_or_duplicate_seeds():
    a, b, c = sample("a"), sample("b"), sample("c")
    c.settings.pop("seed")
    out = repeats.render([[a, b], [c]])
    assert "Repeated seed requests" in out and "omitted" in out
    assert "No complete pairing" in out
    with pytest.raises(ValueError):
        repeats.render([[a, c]])


def test_keep_zero_successes_incidents_and_conflicts():
    a = sample("a")
    a.attempts[0].status = "fail"
    assert "Total wall s per pass —" in repeats.render([[a]])
    a.machine["service_oom_kill"] = 1
    a.conflicts.append("context")
    out = repeats.render([[a]])
    assert "service_oom_kill, context" in out and "timing aggregates withheld" in out


@pytest.mark.parametrize(
    "change",
    [
        "fixture",
        "duplicate",
        "concurrency",
        "timeout_s",
        "purpose",
        "conflicting_scope",
        "machine",
        "budget",
    ],
)
def test_incompatible_inputs(change):
    a, b = sample("a"), sample("b")
    if change == "fixture":
        b.attempts[0].fixture = "v2"
    elif change == "duplicate":
        b.attempts *= 2
    elif change == "budget":
        b.attempts[0].cap = 11
    elif change == "machine":
        b.machine["kernel"] = "changed"
    else:
        b.settings[change] = "validation" if change == "purpose" else 2
    with pytest.raises(ValueError):
        repeats.render([[a, b]] if change in ("conflicting_scope", "machine") else [[a], [b]])


def test_queue_attempts_do_not_multiply_suite_wall_or_mask_failed_trials():
    a, b = sample("a"), sample("b", 4)
    for run in (a, b):
        run.protocol = "parallel-agent-v1"
        run.settings["concurrency"] = 2
        run.evidence.update(client_peak=2, operator_source=run.id)
        run.attempts.append(run.attempts[0].model_copy(update={"trial": 2}))
    b.attempts[1].status = "fail"
    out = repeats.render([[a, b]])
    assert "| fix | 3/4 | 0 |" in out
    assert "Total wall s per pass 6.667." in out
    b.conflicts = ["unconfirmed_overlap"]
    b.evidence["client_peak"] = 1
    assert "Suite timing aggregates withheld" in repeats.render([[a, b]])


def test_decision_diagnostics_separate_answers_arguments_and_actions():
    run = sample("test")
    run.protocol = "tool-decisions-v1"
    run.attempts = [
        Attempt(
            case=f"choice{i}", fixture="v1", status="fail", error="invalid_response", checks=checks
        )
        for i, checks in enumerate(
            [
                {"no_action": True, "answer": False, "complete": True},
                {"no_action": False, "answer": False, "complete": True},
                {
                    "single_call": True,
                    "tool": True,
                    "complete": True,
                    "arguments": False,
                    "utf8_bytes": False,
                },
                {
                    "single_call": True,
                    "tool": False,
                    "complete": True,
                    "arguments": False,
                    "utf8_bytes": False,
                },
                {"single_call": True, "tool": True, "complete": True, "arguments": False},
                {},
            ]
        )
    ]
    text = repeats.render([[run]])
    for detail in (
        "answer mismatch with no call",
        "unexpected call proposed",
        "UTF-8 byte mismatch",
        "tool name, type or ID",
        "arguments",
        "other or missing evidence",
    ):
        assert f"- {detail} · 1" in text
    assert "Failed 6." in text


def test_preflight_invalid_and_skipped_are_distinct():
    run = sample("one")
    run.evidence.update(
        probe_results="read-a pass, read-b pass, edit-a invalid_response, edit-b pass, resume-a missing_prerequisite, resume-b pass",
        probe_passes=4,
    )
    bad = run.model_copy(deep=True)
    bad.id = "two"
    bad.evidence["probe_passes"] = 5
    output = repeats.render([[run, bad]])
    assert "1/2 records verified" in output
    assert "Passed 4/5 sent · invalid replies 1 · dependent skips 1" in output
