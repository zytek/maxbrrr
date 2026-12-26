"""Diagnostic categories never grant access to rejected workspace entries."""

import os
from pathlib import Path

from spark_eval import tasks
from spark_eval.domain import Attempt


def test_rejections_do_not_open_untrusted_entries(tmp_path, monkeypatch):
    src, work = tmp_path / "source", tmp_path / "workspace"
    src.mkdir()
    work.mkdir()
    for name in ("editable", "deleted", "protected", "invalid"):
        (src / name).write_text("before")
    (work / "editable").write_text("after")
    (work / "protected").write_text("oops")
    (work / "invalid").write_bytes(b"\xff")
    (work / "temporary-private-name").write_text("test data")
    (work / "secret-link").symlink_to(src / "deleted")
    (work / "dir").mkdir()
    (work / "too-big").write_bytes(b"x" * (tasks.MAX_FILE + 1))
    os.link(src / "deleted", work / "linked")
    os.mkfifo(work / "pipe")
    read = Path.read_bytes

    def checked_read(path):
        assert path.parent == src or path.name in {"editable", "protected", "invalid"}
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", checked_read)
    files, reasons = tasks._collect_scope(
        src, work, ["editable", "invalid", "too-big", "linked", "secret-link"]
    )
    assert files == {"editable": "after", "protected": "oops"}
    assert reasons == {
        "nonregular",
        "missing",
        "protected",
        "unexpected",
        "encoding",
        "oversize",
        "linked",
    }
    assert tasks.collect(src, work, ["editable"])[1] is False
    record = Attempt(case="repair", outcomes={"scope_rejection_v1": "+".join(sorted(reasons))})
    assert "private-name" not in record.model_dump_json()


def test_extra_file_is_distinguishable_from_protected_edit(tmp_path):
    src, work = tmp_path / "source", tmp_path / "workspace"
    src.mkdir()
    work.mkdir()
    (src / "script").write_text("before")
    (work / "script").write_text("after")
    (work / "__pycache__").mkdir()
    assert tasks._collect_scope(src, work, ["script"]) == ({"script": "after"}, set())
    (work / "scratch").write_text("test")
    assert tasks._collect_scope(src, work, ["script"]) == ({"script": "after"}, {"unexpected"})
    (work / "script").unlink()
    (work / "script").symlink_to(src / "script")
    assert tasks._collect_scope(src, work, ["script"]) == ({}, {"unexpected", "nonregular"})


async def test_extra_artifact_blocks_grade_and_survives_roundtrip(tmp_path, monkeypatch):
    import shutil

    from spark_eval import pi
    from spark_eval.config import Profile
    from spark_eval.domain import Run

    case = "bash-manifest-fix"
    fixture = Path("fixtures/repairs") / case
    shutil.copytree(fixture, tmp_path / fixture)
    run = Run(
        profile="test",
        engine="generic",
        model="model",
        protocol="task-v1",
        evaluator="test",
        settings={},
        attempts=tasks.select(tmp_path, "task", case, 1),
    )

    async def solve(workspace, prompt, **kwargs):
        (workspace / "private-artifact").write_text("stray")
        return pi.PiResult(None, {"elapsed_s": 1}, "done", b"trace")

    async def ready(language):
        return True

    async def no_grade(*args):
        raise AssertionError("an out-of-scope repair reached the verifier")

    monkeypatch.setattr(pi, "run_pi", solve)
    monkeypatch.setattr(tasks, "ready", ready)
    monkeypatch.setattr(tasks, "grade", no_grade)
    await tasks.agent(
        tmp_path,
        run,
        Profile(url="http://stub/v1", model="model", context=131072),
        20,
        lambda: None,
    )
    raw = run.model_dump_json()
    assert "private-artifact" not in raw
    job = Run.model_validate_json(raw).attempts[0]
    assert (job.status, job.error) == ("fail", "edit_scope")
    assert job.outcomes["scope_rejection_v1"] == "unexpected"
