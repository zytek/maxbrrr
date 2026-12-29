"""Offline dual-controller exercises. Both workers must reach the barrier."""

import asyncio
import json
from threading import Barrier

import httpx
import pytest
import typer
from typer.testing import CliRunner

from maxbrrr import cli, config, history, paired, replay, runner, workloads
from maxbrrr.domain import Run, digest, identifier, utc


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.delenv("MAXBRRR_API_KEY", raising=False)
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    dest = tmp_path / ".local/targets.toml"
    dest.parent.mkdir()
    for i, side in enumerate(("spark", "strix"), 1):
        (profiles / f"{side}.toml").write_text(
            f'model="{side}"\nurl="http://127.0.0.1:8000/v1"\nsampling={{seed={i}}}\n'
        )
        with dest.open("a") as out:
            out.write(f'[{side}]\naddress="192.168.10.{i}"\nport=8000\nmodels=["{side}"]\n')
    monkeypatch.setattr(runner, "filemap", lambda _: {"src/module.py": b"demo"})
    monkeypatch.setattr(config, "revision", lambda: "fixed")
    calls = []
    jobs = {}
    fails = {}
    sync = Barrier(2, timeout=5)

    def stage(key, files):
        job = runner.Job.model_validate_json(files["job.json"])
        assert [k for k in files if k.startswith("profiles/")] == [f"profiles/{job.profile}.toml"]
        for name, data in files.items():
            runner.put(tmp_path / key, name, data)
        jobs[key] = job
        return f"cd jobs/{key} && "

    def qualification(prefix, width, quick):
        assert len(jobs) == 2 and quick
        calls.append(("qualified", width))
        if fails.get("capacity"):
            raise replay.ReplayError("Guest qualification failed.")
        return {}

    async def discover(http, p):
        return {"model": p.model}

    async def probe(run, http, p, timeout, save):
        assert run.settings["shared_runner"] == "lima-pair-v1"
        calls.append(("marker", workloads.marker("first")))
        for a in run.attempts:
            a.status = "fail" if fails.get(run.profile) else "pass"

    monkeypatch.setattr(cli, "display", lambda _: None)
    monkeypatch.setattr(config, "machine", dict)
    monkeypatch.setattr(
        config,
        "client",
        lambda timeout: httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: pytest.fail("unexpected request"))
        ),
    )
    monkeypatch.setattr(config, "discover", discover)
    monkeypatch.setattr(workloads, "probe", probe)

    def execute(root, job, prefix, *, stop):
        assert prefix == f"cd jobs/{job.id} && "
        assert jobs[job.id] == job
        assert calls[0] == ("qualified", 2)
        calls.append(("launch", job.target))
        sync.wait()
        if fails.get(job.target) == "transport":
            raise OSError("private host material")
        guest = root / job.id
        code = 0
        try:
            asyncio.run(
                cli.execute(
                    guest,
                    job.profile,
                    None,
                    None,
                    None,
                    job.suite,
                    guest_job=job,
                    inputs=job.inputs,
                    timeout=job.timeout,
                    unified=job.unified,
                    seed=job.seed,
                    unseeded=job.unseeded,
                    smoke=job.smoke,
                    change=job.change,
                )
            )
        except typer.Exit as exc:
            code = exc.exit_code
        rid = (guest / "allocated").read_text()
        files = {
            name: (guest / name).read_bytes()
            for name in (f"results/{rid}.json", f".local/replay/{rid}.json")
        }
        payload = json.dumps(
            {
                "id": rid,
                "job": digest(job.model_dump()),
                "files": json.loads(runner.encode(files)),
                "sha": runner.checksum(files),
            }
        ).encode()
        assert runner.publish(root, job, payload) == rid
        history.atomic(runner.jobdir(root, job.id) / "collected", rid, create=True)
        return code

    monkeypatch.setattr(runner, "stage", stage)
    monkeypatch.setattr(runner, "execute_job", execute)
    monkeypatch.setattr(runner, "qualification", qualification)
    monkeypatch.setattr(runner, "ssh", lambda *a, **k: pytest.fail("unexpected SSH"))

    def invoke(*args):
        return CliRunner().invoke(
            cli.app,
            [
                "--root",
                str(tmp_path),
                "paired",
                "--left-target",
                "spark",
                "--left-profile",
                "spark",
                "--right-target",
                "strix",
                "--right-profile",
                "strix",
                *args,
            ],
        )

    return invoke, jobs, calls, fails


FRESH = ["--original", "--suite", "agent-probe", "--smoke", "--seed", "0", "--timeout", "75"]


def test_parallel_and_repeat(lab, tmp_path):
    invoke, jobs, calls, _fails = lab
    result = invoke(*FRESH)
    assert result.exit_code == 0, (result.exception, result.output)
    a, b = jobs.values()
    assert a.id != b.id and a.pair_entropy and a.pair_entropy == b.pair_entropy
    assert a.seed == b.seed == 0
    assert a.pair_entropy not in result.output
    assert calls[-1] == calls[-2] and calls[-1][0] == "marker"
    assert len(list((tmp_path / "results").glob("*.json"))) == 2
    assert (tmp_path / ".local/pairs" / a.change / "comparison.md").is_file()
    rid = (runner.jobdir(tmp_path, a.id) / "collected").read_text()
    jobs.clear()
    calls.clear()
    result = invoke("--inputs", rid)
    assert result.exit_code == 0, (result.exception, result.output)
    assert len(list((tmp_path / "results").glob("*.json"))) == 4
    for job in jobs.values():
        assert job.inputs == rid and job.seed == 0 and job.smoke and job.timeout == 75
        assert job.pair_entropy == a.pair_entropy and a.change != job.change
    assert invoke("--inputs", rid, "--seed", "999").exit_code == 2


@pytest.mark.parametrize("failure,code,n", [("task", 1, 2), ("transport", 2, 1)])
def test_preserve_partial(lab, tmp_path, failure, code, n):
    invoke, jobs, calls, fails = lab
    fails["spark"] = failure
    result = invoke(*FRESH)
    assert result.exit_code == code, (result.output, result.exception)
    assert "private host material" not in result.output
    assert "strix" in result.output
    assert len(list((tmp_path / "results").glob("*.json"))) == n
    assert len(jobs) == 2
    assert ("Compare with" in result.output) == (n == 2)
    assert sorted(x[1] for x in calls if x[0] == "launch") == ["spark", "strix"]


def test_preflight_guards(lab, tmp_path, monkeypatch):
    invoke, jobs, calls, _fails = lab
    assert invoke(*FRESH, "--dry-run").exit_code == 0
    assert invoke("--suite", "speed", "--seed", "7", "--smoke").exit_code == 2
    assert invoke("--suite", "speed").exit_code == 2
    assert invoke("--suite", "context-curve", "--smoke").exit_code == 2
    with monkeypatch.context() as m:
        m.setenv("MAXBRRR_API_KEY", "private")
        assert invoke(*FRESH).exit_code == 2
    path = tmp_path / ".local/targets.toml"
    path.write_text(path.read_text().replace("10.2", "10.1"))
    result = invoke(*FRESH)
    assert result.exit_code == 2 and "distinct" in result.output
    assert not calls and not jobs


def test_failed_combined_check_starts_neither(lab):
    invoke, jobs, calls, fails = lab
    fails["capacity"] = True
    assert invoke(*FRESH).exit_code == 2
    assert len(jobs) == 2 and calls == [("qualified", 2)]


def test_drift_or_missing_overlap(tmp_path):
    run = Run(
        profile="a",
        engine="generic",
        model="a",
        evaluator="test",
        protocol="agent-probe-v1",
        settings={},
        attempts=[],
        ended=utc(),
        duration_s=1,
        evidence={"input_digest": "a"},
    )
    other = run.model_copy(update={"id": identifier(), "ended": "2020-01-01T10:01:00+00:00"})
    assert paired.overlap(run, other) == 0
    other.evidence = {"input_digest": "b"}
    with pytest.raises(replay.ReplayError):
        paired.compare(tmp_path, run, other)
    assert not (tmp_path / "comparison.md").exists()


def test_single_job_manifest_stays_compatible():
    job = runner.Job(
        id=identifier(),
        target="lab",
        endpoint=runner.Target(address="10.0.0.1", port=8080, models=["demo"]),
        revision="test",
        controller="Mac",
        source="fixed",
        profile="demo",
    )
    assert "pair_entropy" not in json.loads(job.model_dump_json())
    assert "pair_entropy" not in job.model_dump()


def test_scored_execution_requires_both_widths(lab, monkeypatch):
    invoke, jobs, calls, _ = lab
    old = runner.prepare_job

    def with_review(*args, **kwargs):
        job, files = old(*args, **(kwargs | {"smoke": True}))
        return job.model_copy(update={"smoke": False}), files

    def qualify(prefix, width, quick):
        assert quick
        return {"width": width}

    def require(root, source, checked, width):
        assert checked["width"] == width
        calls.append(("qualified", width))
        if width == 2:
            raise replay.ReplayError("Combined capacity unqualified.")

    monkeypatch.setattr(runner, "prepare_job", with_review)
    monkeypatch.setattr(runner, "qualification", qualify)
    monkeypatch.setattr(runner, "require_qualification", require)
    result = invoke("--suite", "agent-probe")
    assert result.exit_code == 2 and "Combined capacity" in result.output
    assert len(jobs) == 2
    assert calls == [("qualified", 1), ("qualified", 1), ("qualified", 2)]


def test_guest_failure_still_collected_once(tmp_path, monkeypatch):
    job = runner.Job(
        id=identifier(),
        target="lab",
        endpoint=runner.Target(address="10.0.0.1", port=8080, models=["demo"]),
        revision="test",
        controller="Mac",
        source="fixed",
        profile="demo",
        suite="agent-probe",
        pair_entropy="f" * 64,
    )
    commands = []
    collected = []
    rid = identifier()

    def ssh(command):
        commands.append(command)
        if "cat allocated" in command:
            return rid.encode()
        if "echo yes" in command:
            return b"yes"
        return b""

    monkeypatch.setattr(runner, "ssh", ssh)
    monkeypatch.setattr(runner, "state", lambda root, key: "exit 2")
    monkeypatch.setattr(runner, "collect_job", lambda root, key: collected.append(key))
    assert runner.execute_job(tmp_path, job, f"cd jobs/{job.id} && ") == 2
    assert collected == [job.id]
    assert sum("systemd-run" in cmd for cmd in commands) == 1
    assert all("tail" not in cmd for cmd in commands)
    assert (runner.jobdir(tmp_path, job.id) / "allocated").read_text() == rid


def test_paired_repository_c2_uses_matching_profile_deadlines(lab, tmp_path, monkeypatch):
    from maxbrrr import repository

    # This dry plan tests deadlines. An isolated guest has no Git checkout.
    monkeypatch.setattr(repository, "snapshot_archive", lambda: b"offline fixture")
    invoke, _, calls, _ = lab
    args = [
        "--suite",
        "repository-hard",
        "--concurrency",
        "2",
        "--seed",
        "101",
        "--smoke",
        "--dry-run",
    ]
    for side in ("spark", "strix"):
        with (tmp_path / "profiles" / f"{side}.toml").open("a") as out:
            out.write('reasoning="xhigh"\n')
    assert invoke(*args).exit_code == 0
    assert invoke(*args, "--timeout", "600").exit_code == 2
    assert not calls


def test_unified_paired_probe_and_replay(lab, tmp_path):
    invoke, jobs, calls, _ = lab
    result = invoke("--suite", "agent-probe", "--smoke", "--seed", "101")
    assert result.exit_code == 0, (result.exception, result.output)
    a, b = jobs.values()
    assert a.unified and b.unified and a.timeout == b.timeout == 1200
    rid = (runner.jobdir(tmp_path, a.id) / "collected").read_text()
    run = history.read(tmp_path, rid)
    assert run.settings["quality_budget"] == "quality-v1"
    assert all(row.cap == 32768 for row in run.attempts)
    calls.clear()
    jobs.clear()
    result = invoke("--inputs", rid)
    assert result.exit_code == 0, (result.exception, result.output)
    assert all(job.unified and job.limit == 32768 for job in jobs.values())


@pytest.mark.parametrize("suite", ["full", "expansion", "application", "application-single"])
def test_paired_flexible_queue_width(lab, suite):
    invoke, _, calls, _ = lab
    args = ["--suite", suite, "--seed", "102", "--smoke", "--dry-run", "--concurrency"]
    assert invoke(*args, "2").exit_code == 0
    assert invoke(*args, "3").exit_code == 2
    assert invoke(*args, "2", "--original").exit_code == 2
    assert not calls


@pytest.mark.parametrize("suite", ["parallel-speed", "mixed-agent"])
def test_paired_load_width(lab, suite):
    invoke, _, calls, _ = lab
    args = ["--suite", suite, "--smoke", "--dry-run", "--concurrency"]
    assert invoke(*args, "2").exit_code == 0
    assert invoke(*args, "3").exit_code == 2
    assert not calls
