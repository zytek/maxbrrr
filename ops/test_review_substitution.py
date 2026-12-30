"""Offline regression controls for the isolated v1 audit."""

import shutil
from types import SimpleNamespace

import pytest
import review_substitution as review

from maxbrrr import hard, history, repo_hard_go


@pytest.fixture(autouse=True)
def original_grader(monkeypatch):
    # Exercise the retrospective tool with the old reference and controls.
    # Real reviews always run in the unmodified, original guest job.
    if hard.VERSION != "repository-hard-v1":
        monkeypatch.setattr(hard, "VERSION", "repository-hard-v1")
        monkeypatch.setattr(repo_hard_go, "_fix_nf", lambda tree: None)
        probes = repo_hard_go.probes
        monkeypatch.setattr(
            repo_hard_go,
            "probes",
            lambda case: {k: v for k, v in probes(case).items() if "_nf" not in k},
        )


def saved(monkeypatch, attempt):
    run = SimpleNamespace(
        interrupted=False,
        ended="done",
        conflicts=[],
        attempts=[attempt],
        settings={"grader": hard.VERSION},
        model_dump=dict,
    )
    monkeypatch.setattr(history, "read", lambda root, rid: run)


async def test_missing_and_incomplete(monkeypatch, tmp_path):
    a = hard.plan(review.CASE)
    saved(monkeypatch, a)
    a.status, a.error = "fail", "pi_timeout"
    result = await review.review(tmp_path, "id")
    assert result["evidence"] == "outside_grading" and result["reference_only"] is None
    a.status, a.error = "pass", None
    result = await review.review(tmp_path, "id")
    assert result["evidence"] == "unavailable" and result["reviewed"] is None
    a.fixture = "bad"
    with pytest.raises(ValueError, match="fixture"):
        await review.review(tmp_path, "id")


@pytest.mark.slow
async def test_preserve_original_and_separate_probe(monkeypatch, tmp_path):
    case = review.CASE
    a = hard.plan(case)
    base = tmp_path / "base"
    hard.stage(case, base)
    work = tmp_path / ".local/tasks/id" / a.key / "workspace"
    shutil.copytree(base, work)
    repo_hard_go.solve(case, work)
    repo_hard_go.add_tests(case, work)
    await hard.grade(a, base, work, tmp_path)
    assert a.status == "pass"
    shutil.copyfile(tmp_path / "changes.patch", work.parent / "changes.patch")
    shutil.rmtree(work)
    saved(monkeypatch, a)
    original = a.model_dump()
    result = await review.review(tmp_path, "id")
    assert result["original"] == result["reference_only"] == "pass"
    assert result["reviewed"] == "fail"
    assert result["candidate_nf"] == {
        "sub_miss": False,
        "gsub_miss": False,
        "sub_hit": True,
        "gsub_hit": True,
    }
    assert a.model_dump() == original
    a.outcomes["patch_hash"] = "mismatch"
    result = await review.review(tmp_path, "id")
    assert result["evidence"] == "unreproduced" and result["reviewed"] is None


@pytest.mark.slow
async def test_fixed_solution_can_expose_the_reference_defect(monkeypatch, tmp_path):
    case = review.CASE
    base = tmp_path / "base"
    hard.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    repo_hard_go.solve(case, work)
    review.correct_reference(work)
    monkeypatch.setitem(repo_hard_go._REPRODUCERS, case, "challenge_spacing")
    repo_hard_go.add_tests(case, work)
    test = work / "interp/regression_test.go"
    import json

    args, _, _, _ = repo_hard_go.probes(case)["challenge_spacing"]
    test.write_text(
        test.read_text().replace(
            json.dumps(args[0]), json.dumps('{n=sub(/zz/,"1",NF); print n,"[" $0 "]"}')
        )
    )
    a = hard.plan(case)
    await hard.grade(a, base, work, tmp_path)
    assert a.status == "fail" and [k for k, v in a.checks.items() if not v] == ["tests_reference"]
    folder = tmp_path / ".local/tasks/id" / a.key
    folder.mkdir(parents=True)
    shutil.copyfile(tmp_path / "changes.patch", folder / "changes.patch")
    saved(monkeypatch, a)
    result = await review.review(tmp_path, "id")
    assert result["reference_only"] == result["reviewed"] == "pass"
    assert result["original"] == "fail"


async def test_changed_verdict_requires_matching_replay(monkeypatch):
    outcomes = iter(["pass", "fail"])

    async def unstable(*args):
        return {
            "original": "fail",
            "reference_only": next(outcomes),
            "reviewed": "pass",
            "evidence": "reproduced",
        }

    monkeypatch.setattr(review, "review", unstable)
    row = await review.confirmed(None, "run")
    assert (
        row["evidence"] == "unstable" and row["reference_only"] is None and row["reviewed"] is None
    )
