"""Offline controller contract. No VM, network or engine is needed."""

import json
from pathlib import Path

import pytest

from spark_eval import history, replay, runner
from spark_eval.domain import Attempt, Run, digest, identifier, utc


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "100.80.2.83", "8.8.8.8", "spark", "169.254.1.1", "::1", "10.0.0.8:123"],
)
def test_lan_only(address):
    with pytest.raises(ValueError):
        runner.Target(address=address, port=9001, models=["demo"])


def test_stage_only_code_and_fixtures(tmp_path: Path):
    for name in (
        "uv.lock",
        "pyproject.toml",
        ".local/private",
        "src/spark_eval/test.py",
        "profiles/production.toml",
    ):
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text("test")
    assert set(runner.filemap(tmp_path)) == {"uv.lock", "pyproject.toml", "src/spark_eval/test.py"}
    (tmp_path / "fixtures").symlink_to(tmp_path / ".local")
    with pytest.raises(ValueError):
        runner.filemap(tmp_path)


def test_qualification_requires_same_identity(tmp_path):
    checks = {"checks": {"identity": {"boot": "initial"}}, "ok": True, "quick": False, "width": 1}
    history.atomic(
        tmp_path / ".local/runner/doctor-1.json", json.dumps({"source": "123", "report": checks})
    )
    runner.require_qualification(tmp_path, "123", checks, 1)
    with pytest.raises(replay.ReplayError):
        runner.require_qualification(tmp_path, "456", checks, 1)
    checks["checks"]["identity"]["boot"] = "changed"
    with pytest.raises(replay.ReplayError):
        runner.require_qualification(tmp_path, "123", checks, 1)


def test_collect_allowlist_and_integrity(tmp_path):
    job = runner.Job(
        id=identifier(),
        target="lab",
        endpoint=runner.Target(address="192.168.1.3", port=8080, models=["demo"]),
        revision="test",
        controller="Mac",
        source="ABC",
        profile="mock",
        suite="task",
    )
    recipe = replay.Bundle(entropy="0" * 64, contract="1" * 64)
    r = Run(
        profile="mock",
        model="demo",
        engine="generic",
        evaluator="test",
        protocol="task-v1",
        settings={"snapshot": "ABC", "timing": "pi-json-v1"},
        evidence={"input_digest": digest(recipe.model_dump())},
        attempts=[Attempt(case="a")],
        ended=utc(),
    )
    frozen = f".local/replay/{r.id}.json"
    trace = f".local/tasks/{r.id}/a.1/trace.bin"
    result = f"results/{r.id}.json"
    files = {
        frozen: recipe.model_dump_json().encode(),
        result: r.model_dump_json().encode(),
        trace: b"private",
    }

    def deliver(**extra):
        data = files | extra
        raw = json.dumps(
            {
                "job": digest(job.model_dump()),
                "id": r.id,
                "files": json.loads(runner.encode(data)),
                "sha": runner.checksum(data),
            }
        ).encode()
        return runner.publish(tmp_path, job, raw)

    for extra in (
        {f".local/tasks/{r.id}/a/secrets": b"bad"},
        {frozen: files[frozen] + b" "},
        {"../bad": b""},
    ):
        with pytest.raises(ValueError):
            deliver(**extra)
        assert not (tmp_path / result).exists()
    assert deliver() == deliver() == r.id
    assert (tmp_path / trace).read_bytes() == b"private"
    with pytest.raises(ValueError):
        deliver(**{trace: b"replacement"})
    assert b"private" not in (tmp_path / result).read_bytes()
