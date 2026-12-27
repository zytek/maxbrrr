"""Static GoAWK admission checks. Compilation and execution belong in the sandbox."""

import shutil
from pathlib import Path

import pytest

from spark_eval import repo_go

GOAWK = Path(__file__).parents[1] / "fixtures/repositories/goawk"


def test_vendored_goawk_has_no_module_dependencies():
    repo_go.verify(GOAWK)
    assert (GOAWK / "go.mod").read_text().split() == [
        "module",
        "github.com/benhoyt/goawk",
        "go",
        "1.20",
    ]
    assert not any(b"//go:generate" in p.read_bytes() for p in GOAWK.rglob("*.go"))
    assert (GOAWK / "LICENSE.txt").is_file()
    assert (GOAWK / "UPSTREAM.md").is_file()


def test_goawk_snapshot_rejects_replaced_modules_and_links(tmp_path):
    copy = tmp_path / "source"
    shutil.copytree(GOAWK, copy)
    (copy / "go.mod").write_text("module unwelcome\n")
    with pytest.raises(ValueError):
        repo_go.prepare(repo_go.TRIM, copy)
    (copy / "go.mod").unlink()
    (copy / "go.mod").symlink_to(GOAWK / "go.mod")
    with pytest.raises(ValueError):
        repo_go.prepare(repo_go.MATCH, copy)


@pytest.mark.parametrize("case", repo_go.CASES)
def test_goawk_issue_and_reference_changes(case, tmp_path):
    work = tmp_path / "work"
    shutil.copytree(GOAWK, work)
    repo_go.prepare(case, work)
    before = {p.relative_to(work).as_posix(): p.read_bytes() for p in work.rglob("*.go")}
    repo_go.solve(case, work)
    changed = {path for path, data in before.items() if (work / path).read_bytes() != data}
    assert changed
    assert all(repo_go.allowed(case, path) for path in changed)
    assert not any(path in repo_go.CASES[case] for path in changed)
    if case == repo_go.MATCH:
        repo_go.verify(work)
    else:
        assert len(changed) > 1
    assert repo_go.allowed(case, "interp/change_test.go")
    for path in (
        "go.mod",
        "go.sum",
        "vendor/external.go",
        "../back.go",
        "/test.go",
        "interp/../x.go",
    ):
        assert not repo_go.allowed(case, path)
