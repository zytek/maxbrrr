"""Private recipes, shuffled workers, prefix reuse and explicit replay lineage."""

import asyncio
from pathlib import Path

import httpx
import pytest

from spark_eval import decisions, harness, history, replay, sessions, single, workloads
from spark_eval.config import Profile
from spark_eval.domain import Run

P = Profile(model="demo", url="http://localhost/v1", context=32768)


def example():
    return Run(
        profile="demo",
        model="demo",
        engine="generic",
        evaluator="test",
        protocol="sessions-v1",
        settings={"timeout_s": 60.0, "seed": 101},
        attempts=sessions.plan(),
    )


async def sample(keys):
    async def work(key):
        await asyncio.sleep(0)
        return key, (workloads.marker(key), replay.challenge("session-" + key, 8))

    return dict(await asyncio.gather(*(work(k) for k in keys)))


async def test_keyed_tasks_across_workers(tmp_path):
    a = example()
    async with httpx.AsyncClient() as http:
        with await replay.prepare(tmp_path, a, None, http, P):
            original = await sample("abc")
        path = tmp_path / ".local/replay" / (a.id + ".json")
        assert path.stat().st_mode & 0o077 == 0
        assert replay.load(tmp_path, a).entropy not in a.model_dump_json()
        assert len(set(original.values())) == 3
        assert original != await sample("abc")
        history.finish(tmp_path, a)
        b = example()
        b.model = "candidate"
        b.settings.pop("seed")
        with await replay.prepare(tmp_path, b, a.id, http, P):
            assert await sample("cba") == original
        assert b.parent == a.id and b.id != a.id and b.evidence == a.evidence
        c = example()
        with await replay.prepare(tmp_path, c, None, http, P):
            assert await sample("abc") != original
        for change in ("fixture", "timeout", "order"):
            other = example()
            if change == "fixture":
                other.attempts[0].fixture = "drift"
            elif change == "timeout":
                other.settings["timeout_s"] = 50.0
            else:
                other.attempts.reverse()
            with pytest.raises(replay.ReplayError, match="changed"):
                await replay.prepare(tmp_path, other, a.id, http, P)
            assert not (tmp_path / ".local/replay" / (other.id + ".json")).exists()
        path.write_text("{}")
        with pytest.raises(replay.ReplayError, match="altered"):
            await replay.prepare(tmp_path, example(), a.id, http, P)
        path.unlink()
        with pytest.raises(replay.ReplayError, match="Missing"):
            replay.load(tmp_path, a)


async def test_filler_size_survives_tokenizer_change(tmp_path):
    def curve():
        r = example()
        r.protocol = "context-curve-v1"
        r.settings.update(limit=1024, sizes_tokens="4096")
        r.attempts = single.plan("context-curve", 1, 1024, "4")
        return r

    a, b = curve(), curve()
    calls = []

    def calibrate(req):
        calls.append(req)
        return httpx.Response(200, json={"count": 3968 if len(calls) > 1 else 1800})

    async with httpx.AsyncClient(transport=httpx.MockTransport(calibrate)) as http:
        key = a.attempts[0].key
        with await replay.prepare(tmp_path, a, None, http, P):
            original = single.filler(replay.curve(key).lines, replay.challenge(key, 6))
            assert len(calls) == 2
        history.finish(tmp_path, a)
        with await replay.prepare(tmp_path, b, a.id, http, P):
            assert len(calls) == 2
            assert single.filler(replay.curve(key).lines, replay.challenge(key, 6)) == original


async def test_dry_plan_does_not_infer_destination(tmp_path):
    a = example()
    async with httpx.AsyncClient() as http:
        await replay.prepare(tmp_path, a, None, http, P)
    args = replay._options(tmp_path, a, replay.load(tmp_path, a))
    assert "101" in args and "--seed" in args and "--inputs" in args and a.id in args
    assert "--profile" not in args and P.url not in args
    a.settings["timeout_s"] = 1.0
    with pytest.raises(replay.ReplayError, match="Restore"):
        replay._options(tmp_path, a, replay.load(tmp_path, a))
    with pytest.raises(replay.ReplayError, match="No frozen inputs"):
        replay.load(Path("."), example())


def test_cli_seed_is_part_of_effective_sampling(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from spark_eval import cli, config

    a = example()
    a.settings.update(config.settings(P.model_copy(update={"sampling": {"seed": 42}}), False, 60.0))
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/demo.toml").write_text(
        'model="demo"\nurl="http://localhost/v1"\ncontext=32768\n'
    )

    async def freeze():
        async with httpx.AsyncClient() as http:
            await replay.prepare(tmp_path, a, None, http, P)

    asyncio.run(freeze())
    history.finish(tmp_path, a)
    calls = []
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kwargs: calls.append(kwargs))
    runner = CliRunner()
    args = ["--root", str(tmp_path), "replay", a.id, "-p", "demo"]
    dry = runner.invoke(cli.app, [*args, "--dry-run"])
    assert dry.exit_code == 0 and not calls and "none detected" in dry.output, dry.output
    assert "stock (legacy default)" in dry.output
    actual = runner.invoke(cli.app, args)
    assert actual.exit_code == 0, (actual.output, actual.exception)
    assert calls[0]["inputs"] == a.id and calls[0]["seed"] == 42


@pytest.fixture
def invoke_replay(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from spark_eval import cli

    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/demo.toml").write_text(
        'model="demo"\nurl="http://localhost/v1"\ncontext=32768\n'
    )
    calls = []
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kwargs: calls.append(kwargs))
    runner = CliRunner()

    def freeze(source):
        async def save():
            async with httpx.AsyncClient() as http:
                await replay.prepare(tmp_path, source, None, http, P)

        asyncio.run(save())
        history.finish(tmp_path, source)

        def invoke(*args):
            return runner.invoke(cli.app, ["--root", str(tmp_path), "replay", source.id, *args])

        return invoke, calls

    return freeze


def test_harness_inheritance_and_explicit_stock(invoke_replay):
    source = example()
    source.settings.update(harness="numbered", harness_digest=harness.fingerprint("numbered"))
    invoke, calls = invoke_replay(source)
    for mode in (["--dry-run"], ["-p", "demo", "--runner", "lima", "--target", "spark"]):
        mismatch = invoke(*mode, "--expect-harness", "stock")
        assert mismatch.exit_code != 0 and "--expect-harness" in mismatch.output
        assert "numbered (inherited)" in mismatch.output
        assert not calls
    dry = invoke("--dry-run", "--expect-harness", "numbered")
    assert dry.exit_code == 0 and "numbered (inherited)" in dry.output and not calls
    actual = invoke("-p", "demo")
    assert actual.exit_code == 0 and "numbered (inherited)" in actual.output
    assert calls[-1]["harness"] == "numbered"
    control = invoke("-p", "demo", "--harness", "stock", "--expect-harness", "stock")
    assert control.exit_code == 0 and "stock (explicit)" in control.output
    assert calls[-1]["harness"] == "stock"


@pytest.mark.parametrize("recorded", [None, "0" * 64])
def test_replay_refuses_changed_or_unverified_treatment(invoke_replay, tmp_path, recorded):
    source = example()
    source.settings["harness"] = "numbered"
    if recorded is not None:
        source.settings["harness_digest"] = recorded
    invoke, calls = invoke_replay(source)
    for mode in (["--dry-run"], ["-p", "demo", "--harness", "numbered"]):
        result = invoke(*mode)
        assert result.exit_code != 0 and "Harness implementation" in result.output
        assert not calls
    assert invoke("--dry-run", "--harness", "stock").exit_code == 0

    async def direct_inputs():
        candidate = example()
        candidate.settings.update(
            harness="numbered", harness_digest=harness.fingerprint("numbered")
        )
        async with httpx.AsyncClient() as http:
            with pytest.raises(replay.ReplayError, match="Harness implementation"):
                await replay.prepare(tmp_path, candidate, source.id, http, P)

    asyncio.run(direct_inputs())


def test_dry_run_rejects_invalid_harness_and_non_pi_treatments(invoke_replay):
    invoke, calls = invoke_replay(example())
    invalid = invoke("--dry-run", "--harness", "unknown")
    assert invalid.exit_code != 0 and "Unsupported harness" in invalid.output
    source = example()
    source.protocol = "tool-decisions-v1"
    source.attempts = decisions.plan()
    invoke, calls = invoke_replay(source)
    for flag in ("--expect-harness", "--harness"):
        invalid = invoke("--dry-run", flag, "example")
        assert invalid.exit_code != 0 and "Pi workload" in invalid.output
    assert invoke("--dry-run").exit_code == 0 and not calls
