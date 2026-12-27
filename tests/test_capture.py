"""Private, explicitly pinned repair admission through the real isolated verifier."""

import asyncio
import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from spark_eval import capture, history, pi, tasks
from spark_eval.cli import app
from spark_eval.config import Profile
from spark_eval.domain import Run


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()

    def git(*args):
        return (
            subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=test",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                cwd=repo,
            )
            .decode()
            .strip()
        )

    git("init", "-q")
    source = repo / "src/corporate.py"
    source.parent.mkdir()
    source.write_text("def increment(x): return x - 1\n")
    (repo / "README").write_text("only visible support")
    (repo / "secret").write_text("never copy")
    (repo / "link").symlink_to("secret")
    git("add", ".")
    git("commit", "-qm", "before")
    base = git("rev-parse", "HEAD")
    source.write_text("def increment(x): return x + 1\n")
    (repo / "README").write_text("hidden change")
    git("commit", "-qam", "after")
    fix = git("rev-parse", "HEAD")
    source.write_text("uncommitted")
    recipe = tmp_path / "capture.toml"
    recipe.write_text(f'''language="python"
base="{base}"
fix="{fix}"
editable=["src/corporate.py"]
visible=["README"]
prompt="Confidential task."
checks=["nonpublic_check","support"]
failing=["nonpublic_check"]
''')
    (tmp_path / "verify.py").write_text("""from pathlib import Path
from grader import report, run
files={"corporate.py":Path("corporate.py").read_bytes()}
result=run(files,"python3","-c","from corporate import increment; print(increment(1))")
report(nonpublic_check=result==(0,b"2\\n"), support=Path("README").read_text()=="only visible support")
""")
    return repo, recipe, base, fix


def test_private_repair_roundtrip(tmp_path, project, monkeypatch):
    repo, recipe, base, fix = project
    result = CliRunner().invoke(
        app, ["--root", str(tmp_path), "capture", "--repo", str(repo), "--recipe", str(recipe)]
    )
    assert result.exit_code == 0, (result.output, result.exception)
    case = result.output.strip()
    task = tasks.fixtures(tmp_path)[case]
    meta = json.loads((task / "task.json").read_text())
    assert meta["base"] == base and meta["fix"] == fix
    assert (repo / "src/corporate.py").read_text() == "uncommitted"
    assert all(case not in suite for suite in tasks.SUITES.values())

    def campaign():
        return Run(
            profile="mock",
            model="model",
            engine="generic",
            evaluator="test",
            protocol="task-v1",
            settings={},
            attempts=tasks.select(tmp_path, "task", case, 1),
        )

    async def solve(workspace: Path, prompt, **kwargs):
        assert "Confidential" in prompt
        assert {f.name for f in workspace.iterdir()} == {"corporate.py", "README"}
        assert "x - 1" in (workspace / "corporate.py").read_text()
        (workspace / "corporate.py").write_text("def increment(x): return x + 1\n")
        return pi.PiResult(None, {"elapsed_s": 1}, "Confidential answer", b"trace")

    monkeypatch.setattr(pi, "run_pi", solve)
    monkeypatch.delenv("SPARK_EVAL_PRIVATE_ENDPOINT", raising=False)
    p = Profile(url="https://example.invalid/v1", model="model", context=131072)
    denied = campaign()
    asyncio.run(tasks.agent(tmp_path, denied, p, 20, lambda: None))
    assert denied.attempts[0].error == "private_endpoint_denied"
    monkeypatch.setenv("SPARK_EVAL_PRIVATE_ENDPOINT", p.url)
    assert not tasks._private_endpoint(p.url + "/other")
    assert tasks._private_endpoint("http://[::1]:8000/v1")
    assert tasks._private_endpoint("http://127.0.0.1:8080/v1")
    r = campaign()
    asyncio.run(tasks.agent(tmp_path, r, p, 20, lambda: None))
    a = r.attempts[0]
    assert a.status == "pass"
    assert a.checks == {"edit_scope": True, "requirement_1": True, "requirement_2": True}
    private = tmp_path / ".local" / "tasks" / r.id / a.key
    assert a.answer_hash == hashlib.sha256((private / "answer.txt").read_bytes()).hexdigest()
    assert (
        a.outcomes["patch_hash"]
        == hashlib.sha256((private / "changes.patch").read_bytes()).hexdigest()
    )
    shared = history.report(r) + r.model_dump_json()
    assert not any(
        word in shared
        for word in ("Confidential", "nonpublic_check", base, fix, "corporate.py", str(repo))
    )
    (task / "prompt.txt").write_text("changed")
    with pytest.raises(ValueError, match="changed private"):
        campaign()


@pytest.mark.parametrize("stage", ["base", "fix"])
async def test_reject_incorrect_expectations(tmp_path, project, stage):
    repo, recipe, _, _ = project
    if stage == "base":
        recipe.write_text(
            recipe.read_text().replace('failing=["nonpublic_check"]', 'failing=["support"]')
        )
    else:
        verifier = tmp_path / "verify.py"
        verifier.write_text(verifier.read_text().replace('b"2', 'b"3'))
    with pytest.raises(typer.BadParameter, match="Unexpected " + stage):
        await capture.admit(tmp_path, repo, recipe)
    assert tasks.fixtures(tmp_path) == {}


def test_only_pinned_flat_text(project):
    repo, _, base, _ = project
    for revision, paths in [
        ("HEAD", ["README"]),
        (base, ["link"]),
        (base, ["../README"]),
        (base, ["README", "README"]),
        (base, ["src"]),
    ]:
        with pytest.raises(ValueError):
            capture.snapshot(repo, revision, paths)


def test_pack_roundtrip_and_replay(tmp_path, project):
    from spark_eval import replay

    repo, recipe, *_ = project
    other = recipe.with_name("second.toml")
    other.write_text(recipe.read_text().replace("Confidential task.", "Second task."))
    args = ["--root", str(tmp_path), "capture-pack", "--repo", str(repo), str(recipe), str(other)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, (result.exception, result.output)
    name = result.output.strip()
    assert name.startswith("pack-") and name not in tasks.fixtures(tmp_path)
    assert CliRunner().invoke(app, args).output.strip() == name
    attempts = tasks.select(tmp_path, "task", name, 2)
    assert len(attempts) == 4 and attempts[0].case == attempts[2].case != attempts[1].case
    r = Run(
        profile="local",
        model="model",
        engine="generic",
        evaluator="test",
        protocol="task-v1",
        settings={"timeout_s": 60},
        attempts=attempts,
    )
    bundle = replay.Bundle(entropy="a" * 64, contract=replay._contract(r))
    assert name in replay._options(tmp_path, r, bundle)
    path = tmp_path / ".local" / "packs" / (name + ".json")
    path.write_text(json.dumps(json.loads(path.read_text())[::-1]))
    with pytest.raises(ValueError):
        tasks.select(tmp_path, "task", name, 1)
    with pytest.raises(ValueError):
        tasks.pack_id([attempts[0].case] * 2)
