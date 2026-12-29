"""Offline diagnostic panels with synthetic grades, fixed schedules and no model access."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from maxbrrr import history, paired, parallel, replay, runner, tasks, width, workloads
from maxbrrr.cli import app
from maxbrrr.config import Profile
from maxbrrr.domain import Run, digest


def blocks(suite="width-panel", seed=401):
    runs = []
    for row in width.schedule(suite, seed, 1):
        w = row["concurrency"]
        r = Run(
            profile="a",
            model="model",
            engine="generic",
            evaluator="test",
            settings={
                "quality_budget": "quality-v1",
                "timing": "pi-json-v1",
                "seed": seed,
                "concurrency": w,
                "snapshot": "qualified",
            },
            evidence={
                "launch_id": "same",
                "review_digest": digest("review"),
                "recipe_digest": digest("recipe"),
                "input_digest": digest(seed),
                "client_peak": w,
                "preflight": "verified",
                "probe_passes": 6,
            },
            protocol=suite + "-v1",
            attempts=parallel.plan(Path("."), suite, w, seed),
            duration_s=80 / w,
        )
        r.ended = r.created
        for a in r.attempts:
            a.metrics.update(
                requests=1, validated_s=10, output_tokens=15, client_overlap_s=4 if w > 1 else 0
            )
            a.outcomes["initial_request_hash"] = digest([a.case, seed])
            a.status = "pass"
        runs.append(r)
    return runs


@pytest.mark.parametrize("suite", ["width-panel", "width-holdout"])
def test_balanced(suite):
    rows = list(width.schedule(suite, 401, 6))
    assert len(rows) == 36
    leads = set()
    for i in range(0, 36, 6):
        group = rows[i : i + 6]
        order = [r["concurrency"] for r in group]
        assert order == order[::-1] and sorted(order[:3]) == [1, 2, 4]
        leads.add(tuple(order[:3]))
        assert [r["inputs_from_block"] for r in group] == [None, 1, 1, 1, 1, 1]
        assert len({tuple(k for batch in r["groups"] for k in batch) for r in group}) == 1
    assert len(leads) == 6
    assert set(parallel.STUDY).isdisjoint(parallel.HOLDOUT)
    assert set(parallel.STUDY + parallel.HOLDOUT) == set(tasks.CORE)
    assert paired.fresh_options(suite, 401, None, False)["unified"]
    assert len(parallel.plan(Path("."), suite, 4, 401)) == 8
    for bad in (3, 8):
        with pytest.raises(ValueError):
            parallel.plan(Path("."), suite, bad, 401)
    with pytest.raises(ValueError):
        parallel.plan(Path("."), "width-study", 4, 401)
    with pytest.raises(ValueError):
        list(width.schedule(suite, 2**31 - 1, 2))


async def test_quartet_barriers(tmp_path, monkeypatch):
    run = blocks()[2]
    assert any(p.endswith("/last.wire.json") for p in runner.artifacts(run))
    active = set()
    observed = []

    async def simulate(*args, only):
        group = run.attempts.index(only) // 4
        active.add(only.case)
        observed.append((group, len(active)))
        await asyncio.sleep(0)
        only.status = "fail" if only == run.attempts[1] else "pass"
        active.remove(only.case)

    monkeypatch.setattr(parallel.tasks, "agent", simulate)
    async with httpx.AsyncClient() as client:
        await parallel.run(
            tmp_path,
            run,
            client,
            Profile(model="m", url="http://localhost/v1"),
            10,
            lambda: None,
            4,
        )
    assert observed == [(g, n) for g in range(2) for n in range(1, 5)]
    assert sum(a.status == "pass" for a in run.attempts) == 7
    assert not parallel.valid_queue(run)  # simulated tasks made no HTTP requests


async def test_private_inputs_across_widths(tmp_path):
    a, _, b, *_ = blocks()
    p = Profile(model="model", context=131072, url="http://127.0.0.1/v1")
    async with httpx.AsyncClient() as client:
        with await replay.prepare(tmp_path, a, None, client, p):
            token = workloads.marker(a.attempts[0].key)
        history.finish(tmp_path, a)
        with await replay.prepare(tmp_path, b, a.id, client, p):
            assert token == workloads.marker(b.attempts[0].key)
        with pytest.raises(replay.ReplayError):
            await replay.prepare(tmp_path, blocks("width-holdout")[2], a.id, client, p)


def test_separate_quality_timing_and_retries():
    rs = blocks()
    for r in rs[2:4]:
        r.attempts[1].status = "fail"
    rs[2].attempts[0].status = "fail"
    result = width.report(rs[::-1])
    c = result["comparisons"][1]
    assert c["quality"]["loss"] == 3 and c["resolved"] == 16
    assert (
        len(c["stable_switches"]) == 1 and c["stable_switches"][0]["case"] == rs[0].attempts[1].case
    )
    assert c["timing"]["saving_pct"] == 75
    assert c["timing"]["loaded"]["passes"] == 13
    retry = result["simulated_validator_retries"]["strategies"][-1]["estimates"][0]
    assert retry["first_pass"] == 6 and retry["recovered"] == 1 and retry["retained"] == 7
    assert retry["extra_s"] == 10
    rs[2].attempts[1].status = "error"
    rs[2].attempts[1].error = "adjudication_pending"
    result = width.report(rs)
    c = result["comparisons"][1]
    assert c["quality"]["loss"] == 2 and c["quality"]["unresolved"] == 1
    assert c["resolved"] == 15 and len(c["timing"]["queue_pairs"]) == 1
    assert result["simulated_validator_retries"]["complete_seeds"] == []


def test_reject_unmatched_or_duplicate():
    runs = blocks()
    for other in (runs[0], blocks("width-holdout")[0], blocks()[0]):
        with pytest.raises(ValueError):
            width.report([*runs, other])
    for key in ("launch_id", "input_digest", "recipe_digest"):
        runs = blocks()
        runs[3].evidence[key] = "other"
        with pytest.raises(ValueError):
            width.report(runs)
    runs = blocks()
    runs[1].attempts[2].outcomes["initial_request_hash"] = digest("different")
    with pytest.raises(ValueError):
        width.report(runs)
    runs[1].attempts[2].outcomes.clear()
    r = width.report(runs)
    assert r["comparisons"][0]["quality"]["unresolved"] == 1
    assert r["widths"][1]["passes"] == 15
    runs[1].attempts.reverse()
    with pytest.raises(ValueError):
        width.report(runs)


def test_missing_and_cli(tmp_path):
    rs = blocks("width-study")
    for r in rs:
        history.finish(tmp_path, r)
    cli = CliRunner()
    result = cli.invoke(app, ["width", "plan", "--count", "1"])
    assert result.exit_code == 0 and len(json.loads(result.stdout)["blocks"]) == 6
    result = cli.invoke(
        app, ["width", "report", "--archive", str(tmp_path), *[r.id for r in rs[:-1]]]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["missing"] == [{"seed": 401, "concurrency": 1, "missing": 1}]
    assert data["comparisons"][0]["timing"] is None
