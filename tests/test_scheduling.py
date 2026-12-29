"""Offline scheduling policy, worker bounds and replay coverage."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from maxbrrr import application, cli, config, history, intervals, paired, parallel, tasks
from maxbrrr.benchmark_plan import STAGES, plan


@pytest.mark.parametrize("strategy", ["serial", "hybrid", "parallel"])
def test_fixed_stage_prefixes(strategy):
    prev = None
    jobs = []
    for stage in STAGES:
        jobs.extend(plan(stage, prev, strategy=strategy))
        assert jobs == plan(stage, strategy=strategy)
        assert len(set(jobs)) == len(jobs)
        prev = stage
    assert jobs[-6:] == plan("load")
    assert len(jobs) == (139 if strategy == "hybrid" else 138)
    for j in jobs[:-6]:
        if strategy == "serial" or j.suite not in parallel.QUALITY_WIDTHS:
            assert j.concurrency == 1
        elif strategy == "parallel":
            assert j.concurrency == 2
        elif j.suite != "repository-hard":
            assert j.concurrency == (2 if j.suite == "full" and j.seed > 103 else 1)


def test_manifest_and_queue_have_identical_overrides():
    args = [
        "plan",
        "--stage",
        "baseline",
        "--strategy",
        "hybrid",
        "--suite-width",
        "expansion=3",
        "--suite-width",
        "application=2",
    ]
    invoke = CliRunner().invoke
    manifest = json.loads(invoke(cli.app, args).output)
    queue = json.loads(invoke(cli.app, [*args, "--format", "queue"]).output)
    assert manifest["version"] == "staged-v4"
    assert manifest["serial_control_seeds"]["full"] == [101, 102, 103]
    assert manifest["serial_control_seeds"]["application"] == [101]
    for job, (suite, width, seed, effort) in zip(manifest["jobs"], queue, strict=True):
        assert [job[k] for k in ("suite", "concurrency", "seed", "effort")] == [
            suite,
            width,
            seed,
            effort,
        ]
        if suite in parallel.FLEXIBLE:
            assert width == (
                1
                if seed == 101 or (suite == "full" and seed <= 103) or suite == "application-single"
                else 3
                if suite == "expansion"
                else 2
            )
    for j in plan("extended", strategy="parallel", workers=4):
        assert j.concurrency == (
            4 if j.suite in parallel.FLEXIBLE else 2 if j.suite == "repository-hard" else 1
        )


@pytest.mark.parametrize(
    "args",
    [
        "plan --strategy parallel --workers 1",
        "plan --strategy hybrid --suite-width journey=2",
        "plan --strategy hybrid --suite-width full=2 --suite-width full=3",
        "plan --strategy hybrid --original",
        "plan --strategy serial --stage load",
        "plan --suite-width expansion=3",
        "run full --concurrency 3 --trials 2",
        "run application --concurrency 2 --original",
        "run expansion --concurrency 8",
        "run sessions --concurrency 2",
    ],
)
def test_bad_schedule(args):
    assert CliRunner().invoke(cli.app, args.split()).exit_code == 2


@pytest.mark.parametrize(
    "suite,width", [("full", 2), ("expansion", 3), ("application", 4), ("application-single", 2)]
)
def test_quality_workers_and_replay(tmp_path, monkeypatch, suite, width):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "fixtures").symlink_to(Path("fixtures").resolve())
    (tmp_path / "profiles/test.toml").write_text(
        'model="demo"\nurl="http://localhost/v1"\nreasoning="high"\ncontext=262144\n'
    )

    async def discover(*args):
        return {"context": 262144}

    async def ready():
        return True

    async def serve(req):
        await asyncio.sleep(0.01)
        return httpx.Response(200)

    called = []

    async def fake_agent(root, run, p, timeout, save, *, only):
        assert only is not None and timeout == 1200
        called.append(only.case)
        only.cap = 32768
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(serve)) as http,
            intervals.post(http, "http://test", {}),
        ):
            pass
        only.status = "pass"
        if only is run.attempts[0]:
            only.status, only.error = "fail", "requirements"

    async def direct(http, p, a, body, timeout):
        from maxbrrr.stream import Response

        assert timeout == 1200 and body["max_tokens"] == 32768
        called.append(a.case)
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client,
            intervals.post(client, "http://test", {}),
        ):
            pass
        a.metrics.update(input_tokens=20, output_tokens=30, cached_tokens=0)
        return Response(text="<html></html>", finish="stop")

    async def grade(a, src, work, folder):
        assert (work / "index.html").read_text() == "<html></html>"
        assert folder.name == a.key
        a.status = "pass"
        if a.case == next(iter(application.CASES)):
            a.status, a.error = "fail", "requirements"

    monkeypatch.setattr(application.workloads, "request", direct)
    monkeypatch.setattr(application, "grade", grade)
    monkeypatch.setattr(config, "discover", discover)
    monkeypatch.setattr(config, "pi_version", lambda: "demo")
    monkeypatch.setattr(application, "preflight", ready)
    monkeypatch.setattr(tasks, "agent", fake_agent)

    def invoke(*args):
        return CliRunner().invoke(cli.app, ["--root", str(tmp_path), *args, "-p", "test"])

    result = invoke("run", suite, "--concurrency", str(width), "--seed", "102")
    assert result.exit_code == 1, (result.exception, result.output)
    (path,) = (tmp_path / "results").glob("*.json")
    r = history.read(tmp_path, path.stem)
    assert parallel.is_queue(r) and parallel.valid_queue(r)
    assert called == list(tasks.SUITES[suite.removesuffix("-single")])
    assert r.settings["concurrency"] == r.evidence["client_peak"] == width
    assert "validated tasks/hour" in result.output
    assert paired.replay_options(tmp_path, r.id)["concurrency"] == width
    assert invoke("replay", r.id).exit_code == 1
    assert called == list(tasks.SUITES[suite.removesuffix("-single")]) * 2
    serial = r.model_copy(deep=True)
    serial.settings["concurrency"] = 1
    assert not parallel.is_queue(serial) and not history.matched(r, serial)
    r.evidence["client_peak"] = width - 1
    assert not parallel.valid_queue(r)
