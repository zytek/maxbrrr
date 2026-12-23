"""Offline advisory judging. No Codex command or inference service is contacted."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spark_eval import history, judge, tasks
from spark_eval.cli import app
from spark_eval.domain import Run


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    (tmp_path / "fixtures").symlink_to(Path("fixtures").resolve())
    repair = tasks.plan(tmp_path / "fixtures/repairs/python-pagination-fix")
    analysis = tasks.plan(tmp_path / "fixtures/analysis/python-batches-review")
    capture = tmp_path / ".local/captures/staging"
    shutil.copytree(tmp_path / "fixtures/repairs/python-pagination-fix", capture)
    name = "private-" + tasks.fingerprint(capture)
    private = tasks.plan(capture.rename(capture.with_name(name)))
    r = Run(
        profile="secret-profile",
        model="secret-model",
        engine="secret-engine",
        evaluator="secret-build",
        protocol="quality-v1",
        settings={"timing": "pi-json-v1"},
        attempts=[repair, analysis, private],
    )
    for a in r.attempts:
        a.status = "fail"
        a.error = "requirements"
        a.checks = {"edit_scope": True, "valid": False}
        folder = tmp_path / ".local/tasks" / r.id / a.key
        folder.mkdir(parents=True)
        for file, content in [
            ("changes.patch", "+ private-change"),
            ("answer.txt", "private-answer"),
            ("trace.bin", "private-trace"),
        ]:
            (folder / file).write_text(content)
        a.outcomes["patch_hash"] = hashlib.sha256(
            (folder / "changes.patch").read_bytes()
        ).hexdigest()
        a.answer_hash = hashlib.sha256((folder / "answer.txt").read_bytes()).hexdigest()
    analysis.status = "error"
    analysis.error = "adjudication_pending"
    history.finish(tmp_path, r)

    def invoke(*args, index=0, model="judge-model"):
        return CliRunner().invoke(
            app,
            [
                "--root",
                str(tmp_path),
                "judge",
                r.id,
                r.attempts[index].key,
                "--model",
                model,
                *args,
            ],
            catch_exceptions=False,
        )

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unapproved call"))
    return r, invoke


def test_preview_is_blinded_and_bound(campaign, tmp_path):
    r, invoke = campaign
    preview = invoke()
    assert preview.exit_code == 0 and "private-change" not in preview.output
    sha = preview.output.split()[-1]
    packet = tmp_path / ".local/judges" / r.id / r.attempts[0].key / f"{sha}.json"
    assert hashlib.sha256(packet.read_bytes()).hexdigest() == sha
    body = packet.read_text()
    assert "private-change" in body
    for secret in ("secret-", "private-trace", "private-answer", r.id, "verify.py", str(tmp_path)):
        assert secret not in body
    assert invoke("--approve-send", sha, index=1).exit_code == 2
    assert invoke("--approve-send", sha, model="different").exit_code == 2
    packet.write_text("changed")
    assert invoke("--approve-send", sha).exit_code == 2
    packet.write_text(body)
    patch = tmp_path / ".local/tasks" / r.id / r.attempts[0].key / "changes.patch"
    patch.write_text("unreviewed")
    assert invoke("--approve-send", sha).exit_code == 2
    assert invoke().exit_code == 2


@pytest.mark.parametrize("index", [0, 1])
def test_advisory_only(campaign, tmp_path, monkeypatch, index):
    r, invoke = campaign

    def codex(command, **kwargs):
        assert command[:2] == ["codex", "exec"] and "--ephemeral" in command
        assert "--ignore-user-config" in command and "read-only" in command
        assert kwargs["timeout"] == 12 and not Path(kwargs["cwd"]).is_relative_to(tmp_path)
        data = json.loads(kwargs["input"])
        assert data["rubric"] == judge.RUBRIC
        if index:
            assert set(data["artifacts"]) == {"answer", "source/batches.py"}
            assert "private-change" not in str(data)
        else:
            assert set(data["artifacts"]) == {"patch"}
        assert "private-change" not in str(command) and "private-answer" not in str(command)
        assert "--no-read-memories" in command and "--no-subagents" in command
        disabled = {command[i + 1] for i, v in enumerate(command) if v == "--disable"}
        assert {"hooks", "computer_use", "shell_tool", "unified_exec"} <= disabled
        assert command[command.index("--web-search") + 1] == "disabled"
        schema = json.loads(Path(command[command.index("--output-schema") + 1]).read_text())
        assert not schema["additionalProperties"]
        out = Path(command[command.index("--output-last-message") + 1])
        finding = {
            "severity": "minor",
            "artifact": "answer",
            "quote": "private-answer",
            "explanation": "private-finding",
        }
        out.write_text(
            json.dumps(
                {
                    "recommendation": "concerns" if index else "clear",
                    "findings": [finding] if index else [],
                }
            )
        )

    sha = invoke(index=index).output.split()[-1]
    monkeypatch.setattr(subprocess, "run", codex)
    for _ in range(2):
        result = invoke("--approve-send", sha, "--timeout", "12", index=index)
        assert result.exit_code == 0 and "private-finding" not in result.output
    folder = tmp_path / ".local/judges" / r.id / r.attempts[index].key
    records = [json.loads(path.read_text()) for path in folder.glob("review-*.json")]
    assert len(records) == 2
    assert all(record["judge_s"] >= 0 and record["preview_sha256"] == sha for record in records)
    assert records[0]["deterministic_status"] == ("error" if index else "fail")
    assert records[0]["advice"]["recommendation"] == ("concerns" if index else "clear")
    assert history.read(tmp_path, r.id) == r


@pytest.mark.parametrize("error", ["timeout", "invalid_advice", "codex_unavailable"])
def test_failed_judge_keeps_history(campaign, tmp_path, monkeypatch, error):
    r, invoke = campaign

    def codex(command, **kwargs):
        if error == "timeout":
            raise subprocess.TimeoutExpired("private", 12)
        if error == "codex_unavailable":
            raise FileNotFoundError("private")
        out = Path(command[command.index("--output-last-message") + 1])
        finding = {
            "severity": "critical",
            "artifact": "patch",
            "quote": "invented",
            "explanation": "private-finding",
        }
        out.write_text(json.dumps({"recommendation": "concerns", "findings": [finding]}))

    sha = invoke().output.split()[-1]
    monkeypatch.setattr(subprocess, "run", codex)
    result = invoke("--approve-send", sha)
    assert result.exit_code == 1 and error in result.output
    review = next((tmp_path / ".local/judges").rglob("review-*.json"))
    assert json.loads(review.read_text())["error"] == error
    assert "private-finding" not in result.output + review.read_text()
    assert history.read(tmp_path, r.id) == r


def test_capture_requires_individual_preview(campaign, tmp_path):
    r, invoke = campaign
    sha = invoke().output.split()[-1]
    assert invoke("--approve-send", sha, index=2).exit_code == 2
    assert invoke(index=2).exit_code == 0
    packet = tmp_path / ".local/judges" / r.id / r.attempts[2].key / f"{sha}.json"
    assert set(json.loads(packet.read_text())["artifacts"]) == {"patch"}
    assert "private-" + r.attempts[2].fixture not in packet.read_text()
    fixture = tmp_path / ".local/captures" / r.attempts[2].case
    (fixture / "prompt.txt").write_text("different task")
    assert invoke("--approve-send", sha, index=2).exit_code == 2
