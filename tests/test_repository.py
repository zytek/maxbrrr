"""Exercise the same pinned trees, candidate export and independent grader as Pi."""

import shutil

import pytest

from maxbrrr import repository as repo
from maxbrrr import sandbox, tasks
from maxbrrr.domain import Attempt


def test_installed_suite_and_digest(tmp_path, monkeypatch):
    cases = tasks.select(tmp_path, "repository", None, 2)
    assert [a.case for a in cases] == list(repo.CASES) * 2
    assert len({a.fixture for a in cases}) == 4
    assert all(a.fixture == b.fixture for a, b in zip(cases[:4], cases[4:], strict=True))
    assert not set(repo.CASES).intersection(tasks.CORE)
    files = repo.snapshot_files()
    assert len(files) == 90
    assert all(name.startswith(("src/maxbrrr/", "tests/")) for name in files)
    assert b"from maxbrrr" in files["tests/test_stream.py"]
    assert b"MAXBRRR_API_KEY" in files["src/maxbrrr/config.py"]
    assert b'["brrr", "--root"' in files["tests/test_cli_offline.py"]
    monkeypatch.setattr(repo, "SOURCE", "0" * 64)
    with pytest.raises(ValueError, match="snapshot changed"):
        repo.stage(repo.CASES[0], tmp_path / "work")


@pytest.mark.parametrize("case", repo.CASES)
def test_scope_and_reference(case, tmp_path):
    base = tmp_path / "base"
    prompt = repo.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    assert not (work / ".git").exists()
    assert "challenge_" not in prompt
    repo.spec(case).solve(case, work)
    patch = tmp_path / "changes.patch"
    assert repo.collect(case, base, work, patch)
    assert patch.stat().st_size > 0
    existing = next(work.rglob("*_test.go" if case.startswith("repo-go") else "test_*.py"))
    existing.write_text("")
    with pytest.raises(ValueError):
        repo.collect(case, base, work, patch)


@pytest.mark.parametrize("fault", ["deleted", "symlink", "extra", "invalid", "hardlink"])
def test_scope_rejects_bad_transfers(tmp_path, fault):
    base = tmp_path / "base"
    case = "repo-py-firmware"
    repo.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)
    path = work / "src/maxbrrr/firmware.py"
    if fault == "deleted":
        path.unlink()
    elif fault == "symlink":
        path.unlink()
        path.symlink_to(base / "reproduce.py")
    elif fault == "extra":
        (work / "new.py").write_text("pass")
    elif fault == "invalid":
        path.write_bytes(b"\xff")
    else:
        (work / "link").hardlink_to(path)
    with pytest.raises(ValueError):
        repo.collect(case, base, work, tmp_path / "p")


def test_check_infrastructure_separate_from_failures():
    a = Attempt(case=repo.CASES[0])
    for key in ("timed_out", "truncated"):
        assert not repo.valid_result(sandbox.Result(0, b"", b"", **{key: True}), key, a)
    assert a.outcomes == {"timed_out": "timeout", "truncated": "output_limit"}
    with pytest.raises(RuntimeError):
        repo.valid_result(sandbox.Result(125, b"", b""), "probe", a)


# Deliberately plausible partial changes with one or more missing properties.
MUTATIONS = {
    "repo-py-go-events": (
        "src/maxbrrr/go_timing.py",
        "not current.strip()",
        "not current",
        "challenge_blank",
    ),
    "repo-py-firmware": (
        "src/maxbrrr/firmware.py",
        'devices.extend(device["Children"])',
        'devices.extend(child for child in device["Children"] if isinstance(child,dict) and child.get("Plugin")!="unknown")',
        "challenge_nested",
    ),
    "repo-go-match": (
        "interp/vm.go",
        "utf8.RuneCountInString(s[loc[0]:loc[1]])",
        "loc[1]-loc[0]",
        "challenge_length",
    ),
    "repo-go-trimheader": (
        "interp/io.go",
        "strings.TrimSpace(name)",
        'strings.Trim(name, " ")',
        "challenge_tsv",
    ),
}


@pytest.mark.slow
@pytest.mark.parametrize("case", repo.CASES)
async def test_real_repository_calibration(tmp_path, case):
    base = tmp_path / "base"
    repo.stage(case, base)
    work = tmp_path / "work"
    shutil.copytree(base, work)

    async def grade():
        a = repo.plan(case)
        await repo.grade(a, base, work, tmp_path)
        return a

    before = await grade()
    assert before.status == "fail"
    assert set(repo.spec(case).probes(case)) <= before.checks.keys()
    assert all(
        ok == (not k.startswith("challenge_") and k != "implementation")
        for k, ok in before.checks.items()
    ), before.checks
    repo.spec(case).solve(case, work)
    fixed = await grade()
    assert fixed.status == "pass" and all(fixed.checks.values()), fixed.checks
    name, old, new, expected = MUTATIONS[case]
    path = work / name
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    partial = await grade()
    assert partial.status == "fail" and partial.checks[expected] is False, partial.checks
    assert all(ok for k, ok in partial.checks.items() if k.startswith("control_"))
