import hashlib
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spark_eval import analysis_tasks, history, tasks
from spark_eval.cli import app
from spark_eval.domain import Run

ROOT = Path(__file__).parents[1]
RID = "secret-setup-run"


def setup_case(root, case, broken=False):
    task = root / "fixtures/analysis" / case
    shutil.copytree(ROOT / "fixtures/analysis" / case, task)
    meta = json.loads((task / "task.json").read_text())
    lines = (task / "workspace" / meta["file"]).read_text().splitlines()
    if meta["kind"] == "investigation":
        obj = {k: meta[k] for k in ("file", "trigger", "expected", "actual", "cause", "trace")}
        obj.update(line=meta["line"] + 1, evidence=lines[meta["line"] - 1].strip())
    else:
        n = meta["defects"]["alias"][0]
        finding = {
            "file": meta["file"],
            "line": n + 1,
            "evidence": lines[n - 1].strip(),
            "trigger": "loop",
        }
        finding.update({k: meta["probes"]["loop"][k] for k in ("expected", "actual")})
        obj = {"verdict": "defects", "findings": [finding]}
    raw = "bad-format" if broken else json.dumps(obj)
    a = tasks.plan(task)
    checks, metrics = analysis_tasks.score(task, raw)
    a.checks = {"edit_scope": True, **checks}
    a.metrics = metrics
    a.status = "fail"
    a.error = "requirements"
    a.answer_hash = hashlib.sha256(raw.encode()).hexdigest()
    r = Run(
        id=RID,
        profile="secret-profile",
        model="secret-model",
        protocol="task-v1",
        engine="generic",
        evaluator="test",
        settings={},
        attempts=[a],
    )
    source = root / ".local/tasks" / r.id / a.key / "answer.txt"
    source.parent.mkdir(parents=True)
    source.write_text(raw)
    history.finish(root, r)
    return source, task


def invoke(root, *args, ok=True):
    res = CliRunner().invoke(app, ["--root", str(root), "assessment", *args])
    assert res.exit_code == (0 if ok else 2), (res.output, res.exception)
    return res.output


def decide(root, ticket, *args, ok=True):
    return invoke(
        root, "adjudicate", ticket, *args, "--reviewer", "sam", "--reason", "alternate-line", ok=ok
    )


@pytest.mark.parametrize(
    ("case", "broken"),
    [
        ("go-snapshots-review", False),
        ("python-frames-investigation", False),
        ("go-snapshots-review", True),
    ],
)
def test_blinded_decision(tmp_path, case, broken):
    source, _ = setup_case(tmp_path, case, broken)
    original = (tmp_path / "results" / f"{RID}.json").read_bytes()
    queue = invoke(tmp_path, "queue", RID)
    path = tmp_path / queue.splitlines()[0]
    assert "secret-" not in queue + path.read_text()
    assert path.stat().st_mode & 0o077 == 0
    assert json.loads(path.read_text())["answer"] == source.read_text()
    assert "unresolved 1" in queue
    old = decide(tmp_path, path.stem, "supported").split()[1]
    result = invoke(tmp_path, "decisions", RID)
    assert "strict 0/1" in result and "supported 1" in result
    assert path.stem not in invoke(tmp_path, "queue", RID)
    decide(tmp_path, path.stem, "unsupported", ok=False)
    decide(tmp_path, path.stem, "unresolved", "--supersedes", old)
    assert "unresolved 1" in invoke(tmp_path, "decisions", RID)
    decide(tmp_path, path.stem, "supported", "--supersedes", old, ok=False)
    folder = tmp_path / ".local/adjudication/decisions" / path.stem
    assert len(list(folder.glob("*.json"))) == 2
    assert (tmp_path / "results" / f"{RID}.json").read_bytes() == original
    prior = folder / "000001.json"
    prior.write_text(prior.read_text().replace("unresolved", "supported"))
    invoke(tmp_path, "decisions", RID, ok=False)


@pytest.mark.parametrize("change", ["fixture", "answer", "packet", "link"])
def test_changed_evidence(tmp_path, change):
    source, task = setup_case(tmp_path, "go-snapshots-review")
    packet = tmp_path / invoke(tmp_path, "queue", RID).splitlines()[0]
    if change == "fixture":
        (task / "prompt.txt").write_text("different")
    elif change == "answer":
        source.write_text("changed")
    elif change == "packet":
        packet.write_text("changed")
    else:
        source.rename(tmp_path / "moved")
        source.symlink_to(tmp_path / "moved")
    decide(tmp_path, packet.stem, "supported", ok=False)
    if change != "packet":
        assert "unavailable 1" in invoke(tmp_path, "decisions", RID)


def test_pending_witness_is_reviewable(tmp_path):
    from spark_eval.adjudication import _candidate

    setup_case(tmp_path, "go-snapshots-review")
    a = history.read(tmp_path, RID).attempts[0]
    a.status, a.error = "error", "adjudication_pending"
    assert _candidate(a)
    a.error = "grader_error"
    assert not _candidate(a)
