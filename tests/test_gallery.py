import hashlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spark_eval import gallery, guest, history
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run, digest


def example():
    return Run(
        id="sample",
        profile="test",
        engine="generic",
        model="test",
        evaluator="test",
        protocol="application-v1",
        settings={"grader": "application-v1", "timing": "pi-json-v1"},
        attempts=[
            Attempt(
                case="app-ledger",
                status="fail",
                checks={"challenge_bars": False},
            )
        ],
    )


def test_inert_private_gallery(tmp_path):
    r = example()
    a = r.attempts[0]
    folder = tmp_path / ".local/tasks" / r.id / a.key
    folder.mkdir(parents=True)
    source = b"</pre><script>alert('hello')</script><img src=https://invalid>"
    for name in ("application.txt", "answer.txt", "prompt.txt", "grader.log"):
        (folder / name).write_bytes(source)
    (folder / "trace.bin").write_bytes(
        b'1\t{"type":"tool_execution_start","toolCallId":"hidden","toolName":"bash","testCommandV1":true,"args":{"command":"secret"}}\n2\t{"type":"tool_execution_end","toolCallId":"hidden","isError":true}\n--- stderr ---\nsecret'
    )
    a.answer_hash = a.outcomes["source_hash"] = hashlib.sha256(source).hexdigest()
    a.outcomes["before_hash"] = "bad"
    (folder / "before.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    history.atomic(tmp_path / "results/sample.json", r.model_dump_json())
    result = CliRunner().invoke(app, ["--root", str(tmp_path), "gallery", "sample"])
    assert result.exit_code == 0, result.output
    index = Path(result.stdout.strip())
    assert index.parent.parent == tmp_path.resolve() / ".local/gallery"
    assert index.stat().st_mode & 0o777 == 0o600 and index.parent.stat().st_mode & 0o777 == 0o700
    card = (index.parent / "0.html").read_text()
    assert "default-src 'none'" in card and card.count("&lt;script&gt;") == 4
    assert "<script>" not in card and "data:image/jpeg" not in card
    assert "secret" not in card and "hidden" not in card
    assert "bash (test) failed" in card and "challenge_bars" in card
    assert not (tmp_path / "reports").exists()
    (folder / "answer.txt").write_text("swapped")
    assert "swapped" not in gallery._card(tmp_path.resolve(), r, a)


def test_old_layouts_and_blocked_checks(tmp_path):
    r = example()
    a = r.attempts[0]
    r.protocol = "journey-v1"
    r.settings = {}
    folder = tmp_path / ".local/tasks" / r.id / a.key
    folder.mkdir(parents=True)
    (folder / "answer.txt").write_text("journey answer")
    a.answer_hash = digest("journey answer")
    a.checks = {"answer_format": False, "dependent_check": False}
    html = gallery._card(tmp_path.resolve(), r, a)
    assert "journey answer" in html and "dependent_check" not in html
    r.protocol = "sessions-v1"
    (folder.parent / (a.case + ".trace")).write_bytes(b'1\t{"type":"agent_settled"}')
    assert "agent_settled" in gallery._card(tmp_path.resolve(), r, a)


def test_no_linked_inputs_or_output(tmp_path):
    private = tmp_path / ".local"
    private.mkdir()
    link = private / "gallery"
    link.symlink_to(tmp_path, target_is_directory=True)
    assert gallery._read(link / "sensitive.txt") is None
    with pytest.raises(ValueError):
        gallery.build(tmp_path, [example()])


def test_transfer_keeps_originals_and_reports_omissions(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    r = example()
    folder = root / ".local/tasks" / r.id / r.attempts[0].key
    folder.mkdir(parents=True)
    (folder / "answer.txt").write_bytes(b"ok")
    (folder / "before.jpg").write_bytes(b"x" * 512)
    monkeypatch.setattr(guest, "LIMIT", len(r.model_dump_json().encode()) + 2)
    files, omitted = guest.collect(root, r)
    assert len(files) == 2 and omitted == 1 and b"ok" in files.values()
    assert (folder / "before.jpg").exists()
