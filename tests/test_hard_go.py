"""Static task integrity. Real Go execution belongs to the isolated suite calibration."""

import shutil
from pathlib import Path

import pytest

from maxbrrr import repo_go
from maxbrrr import repo_hard_go as hard

GOAWK = Path(__file__).parents[1] / "fixtures/repositories/goawk"


@pytest.mark.parametrize("case", hard.CASES)
def test_hard_go_uses_real_app_and_distinct_public_interface(case, tmp_path):
    work = tmp_path / "source"
    shutil.copytree(GOAWK, work)
    assert case not in repo_go.CASES
    hard.prepare(case, work)
    assert (work / "go.mod").read_bytes() == (GOAWK / "go.mod").read_bytes()
    checks = hard.probes(case)
    assert hard.DESCRIPTIONS[case].keys() == checks.keys()
    assert all(5 <= len(label.split()) <= 10 for label in hard.DESCRIPTIONS[case].values())
    assert sum(k.startswith("control_") for k in checks) >= 3
    assert sum(k.startswith("challenge_") for k in checks) >= 5
    assert all(
        args and isinstance(stdin, bytes) and code in (0, 1) and isinstance(expected, bytes)
        for args, stdin, code, expected in checks.values()
    )
    before = {p.relative_to(work).as_posix(): p.read_bytes() for p in work.rglob("*.go")}
    hard.solve(case, work)
    changed = {path for path, data in before.items() if (work / path).read_bytes() != data}
    assert len(changed) >= 2
    assert all(hard.allowed(case, p) and not p.endswith("_test.go") for p in changed)
    if case in (hard.FIELDS, hard.SUB, hard.ARRAYS):
        restored = tmp_path / "restored"
        shutil.copytree(work, restored)
        if case == hard.SUB:
            # Only the compiler fix differs from the upstream tree.
            compiler = "internal/compiler/compiler.go"
            assert compiler in changed
            shutil.copyfile(GOAWK / compiler, restored / compiler)
        repo_go.verify(restored)
    path, old, partial, check = hard.MUTATIONS[case]
    assert check in checks and check.startswith("challenge_")
    assert old != partial and (work / path).read_text().count(old) == 1
    hard.add_tests(case, work)
    assert hard.allowed(case, "interp/regression_test.go")
    assert "func TestRegression(" in (work / "interp/regression_test.go").read_text()
    assert all(not hard.allowed(case, p) for p in ("go.mod", "go.sum", "../x.go", "vendor/a.go"))


def test_hard_go_fails_closed_on_missing_issue_or_tampered_snapshot(tmp_path):
    work = tmp_path / "source"
    shutil.copytree(GOAWK, work)
    with pytest.raises(ValueError):
        hard.prepare("not-an-issue", work)
    (work / "goawk.go").write_text("package main")
    with pytest.raises(ValueError):
        hard.prepare(hard.FPAT, work)
