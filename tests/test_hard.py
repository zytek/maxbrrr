"""End-to-end calibration against the real, isolated compiler and Python worker."""

import shutil

import pytest

from maxbrrr import hard, repository, tasks


def test_separate_plan(tmp_path):
    plan = tasks.select(tmp_path, "repository-hard", None, 2)
    assert len(plan) == 24 and len({a.fixture for a in plan}) == 12
    assert [a.case for a in plan] == list(hard.CASES) * 2
    assert set(hard.CASES).isdisjoint(repository.CASES)
    for case in hard.CASES:
        module = hard.spec(case)
        assert module.DESCRIPTIONS[case].keys() == module.probes(case).keys()
        assert tasks.select(tmp_path, "task", case, 1)[0].fixture == hard.plan(case).fixture


@pytest.mark.slow
@pytest.mark.parametrize("case", hard.CASES)
async def test_real_hard_calibration(case, tmp_path):
    base = tmp_path / "base"
    assert "assertion" in hard.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    module = hard.spec(case)

    async def grade():
        attempt = hard.plan(case)
        await hard.grade(attempt, base, work, tmp_path)
        assert module.probes(case).keys() <= attempt.checks.keys(), attempt
        return attempt

    original = await grade()
    assert original.status == "fail"
    assert original.outcomes["tests_base"] == "missing"
    assert all(original.checks[k] == k.startswith("control_") for k in module.probes(case)), (
        original
    )
    module.solve(case, work)
    module.add_tests(case, work)
    solved = await grade()
    assert solved.status == "pass", (solved.checks, solved.outcomes)
    assert solved.metrics["test_quality"] == solved.metrics["functional_pass"] == 1
    assert [solved.outcomes["tests_" + s] for s in ("base", "candidate", "reference")] == [
        "assertion",
        "pass",
        "pass",
    ]
    _, tests = hard.collect(case, base, work)
    for name in tests:
        (work / name).unlink()
    name, old, new, expected = module.MUTATIONS[case]
    path = work / name
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))
    partial = await grade()
    assert partial.status == "fail" and not partial.checks[expected], partial
    assert all(ok for key, ok in partial.checks.items() if key.startswith("control_"))
    assert partial.metrics["functional_pass"] == partial.metrics["test_quality"] == 0


@pytest.mark.parametrize("case", hard.CASES[:2])
def test_existing_tests_protected(case, tmp_path):
    base = tmp_path / "base"
    hard.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    path = next(work.rglob("*_test.go" if case.startswith("repo-go") else "test_*.py"))
    path.write_bytes(b"bad")
    with pytest.raises(ValueError):
        hard.collect(case, base, work)


def test_failure_report_includes_explanations_without_traces(tmp_path):
    import json

    from typer.testing import CliRunner

    from maxbrrr import cli, history
    from maxbrrr.domain import Attempt, Run

    case = hard.CASES[0]
    mod = hard.spec(case)
    key = mod.MUTATIONS[case][3]
    a = Attempt(
        case=case,
        status="fail",
        error="requirements",
        checks={key: False, "tests_present": True, "tests_reference": False},
        metrics={
            key + "_actual_exit": 1,
            key + "_expected_exit": 0,
            "functional_pass": 0,
            "test_quality": 0,
        },
        outcomes={
            key: "exit_mismatch",
            "tests_reference": "assertion",
            "untrusted": "private_marker",
        },
    )
    run = Run(
        profile="a",
        engine="generic",
        model="a",
        protocol=hard.VERSION,
        evaluator="demo",
        settings={"grader": hard.VERSION, "timing": "pi-json-v1"},
        attempts=[a],
    )
    history.finish(tmp_path, run)
    result = CliRunner().invoke(cli.app, ["--root", str(tmp_path), "failures", run.id, "--as-json"])
    row = json.loads(result.output)["non_passes"][0]
    assert row["category"] == "requested behavior"
    for text in (" ".join(row["details"]), history.report(run), history.compare(run, run)):
        assert mod.DESCRIPTIONS[case][key] in text
        assert "exit expected 0, observed 1" in text
        assert "Reference solution · assertion failed" in text
        assert "private_marker" not in text


def test_solo_and_paired_times_stay_separate():
    from maxbrrr import history
    from maxbrrr.domain import Attempt, Run

    solo = Run(
        profile="a",
        engine="generic",
        model="a",
        protocol=history.VERSION,
        evaluator="demo",
        settings={},
        attempts=[Attempt(case="test")],
    )
    pair = solo.model_copy(update={"settings": {"shared_runner": "lima-pair-v1"}})
    assert history.timing_exclusions(solo, pair, history.matched(solo, pair)) == {
        "test.1": ["shared_runner"]
    }
    assert "shared guest workload" in history.eligibility(pair)


async def test_missing_python_tools_do_not_abandon_run(tmp_path, monkeypatch):
    from maxbrrr import config, test_quality
    from maxbrrr.domain import Run

    def missing():
        raise RuntimeError("no dependencies")

    monkeypatch.setattr(test_quality, "dependencies", missing)
    run = Run(
        profile="a",
        engine="generic",
        model="a",
        protocol=hard.VERSION,
        evaluator="demo",
        settings={},
        attempts=[hard.plan(case) for case in hard.CASES[:4:2]],
    )
    p = config.Profile(model="demo", url="http://127.0.0.1:8000/v1", context=65536)
    await tasks.agent(tmp_path, run, p, 30, lambda: None)
    assert [a.error for a in run.attempts] == ["missing_toolchain"] * 2


def test_hard_versions_stay_distinct():
    from maxbrrr import benchmark_plan, history, repo_hard_go
    from maxbrrr.domain import Run

    assert hard.VERSION == "repository-hard-v2"
    assert (
        benchmark_plan.Job("repository-hard", 101, "high", original=True).specification()[
            "required_grader"
        ]
        == "repository-hard-v1"
    )
    assert (
        benchmark_plan.Job("repository-hard", 101, "high", 2).specification()["required_grader"]
        == hard.VERSION
    )
    v2 = Run(
        profile="p",
        engine="generic",
        model="m",
        evaluator="test",
        protocol="repository-hard-v1",
        settings={"grader": hard.VERSION},
        attempts=[hard.plan(repo_hard_go.SUB)],
    )
    v1 = v2.model_copy(update={"settings": {"grader": "repository-hard-v1"}})
    assert "Test quality · repository-hard-v2" in history.report(v2)
    assert history.matched(v2, v2)
    assert not history.matched(v1, v2)
    assert all("Test quality" in history.report(r) for r in (v1, v2))


@pytest.mark.slow
async def test_nf_miss_was_invisible_to_the_old_controls(tmp_path, monkeypatch):
    from maxbrrr import repo_hard_go as go

    case = go.SUB
    base = tmp_path / "base"
    assert "NF itself" in hard.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    with monkeypatch.context() as legacy:
        legacy.setattr(go, "_fix_nf", lambda tree: None)
        go.solve(case, work)
    a = hard.plan(case)
    with (tmp_path / "diagnostic").open("wb") as log:
        await hard.behavior(case, work, log, a)
    assert {k for k, ok in a.checks.items() if not ok} == {
        "challenge_nf_sub",
        "challenge_nf_gsub",
        "challenge_nested_nf",
    }
