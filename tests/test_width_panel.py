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
            duration_s=10 * len(row["groups"]),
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


def test_reject_validation_or_unverified():
    for key in ("validation", "blocked", None):
        rs = blocks()
        for r in rs:
            if key == "validation":
                r.settings["purpose"] = key
            else:
                r.evidence["preflight"] = key
        with pytest.raises(ValueError, match="verified preflight"):
            width.report(rs)


@pytest.mark.parametrize(
    "key",
    [
        "context",
        "quantization",
        "runtime_info",
        "thinking_budget",
        "thinking_budget_source",
        "recipe_slots",
    ],
)
def test_observed_setting_drift(key):
    rs = blocks()
    rs[0].evidence[key] = "changed"
    with pytest.raises(ValueError, match="deployments"):
        width.report(rs)


def test_refresh_inventory_and_incidents():
    rs = blocks()
    for i, r in enumerate(rs):
        r.machine.update(
            server_digest=digest(i),
            server_captured_at=str(i),
            service_samples=i,
            server_ram_mib=64000,
        )
        r.evidence.update(operator_source=str(i), probe_passes=i)
    assert width.report(rs)["widths"][0]["passes"] == 16
    rs[0].machine["service_oom"] = 1
    result = width.report(rs)
    assert result["widths"][0]["passes"] == 16
    assert result["comparisons"][0]["resolved"] == 8
    assert result["runs"][0]["timing_exclusions"] == ["service_oom"]
    rs[0].machine["server_ram_mib"] = 32000
    with pytest.raises(ValueError, match="deployments"):
        width.report(rs)


def test_cost_includes_excluded_queue_without_changing_matched_timing():
    rs = blocks()
    rs[1].duration_s = 140
    rs[1].attempts[0].status = "error"
    data = width.report(rs)
    observed = data["widths"][1]
    assert observed["passes"] == 15 and observed["unresolved"] == 1
    assert observed["collection_cost"] == {
        "version": "queue-cost-v1",
        "queues": 2,
        "missing_durations": 0,
        "unfinished": 0,
        "observed_s": 180,
        "timing_ineligible_s": 140,
        "observed_passes_per_hour": 300,
    }
    assert data["comparisons"][0]["timing"]["loaded"]["wall_s"] == 40


@pytest.mark.parametrize("seconds", [0, -1, None, float("inf"), float("nan")])
def test_cost_incomplete_or_unmeasured(seconds):
    a, b = blocks()[1:3]
    a.duration_s = seconds
    b.interrupted = True
    serial, pair, quartet = [w["collection_cost"] for w in width.report([a, b])["widths"]]
    assert serial["queues"] == 0 and serial["observed_s"] is None
    assert pair["missing_durations"] == 1 and pair["observed_s"] is None
    assert quartet["unfinished"] == 1 and quartet["observed_s"] == 20
    assert all(c["observed_passes_per_hour"] is None for c in (serial, pair, quartet))


def test_cost_keeps_partial_seconds_and_suppresses_rate():
    rs = blocks()
    rs[1].duration_s = None
    pair = width.report(rs)["widths"][1]["collection_cost"]
    assert pair["observed_s"] == 40
    assert pair["missing_durations"] == 1
    assert pair["timing_ineligible_s"] == 0
    assert pair["observed_passes_per_hour"] is None


def test_conflict_does_not_remove_descriptive_grades():
    rs = blocks()
    r = rs[2]
    r.conflicts.append("limit")
    r.attempts[0].flags.append("over_cap")
    r.attempts[1].status = "fail"
    result = width.report(rs)
    assert result["widths"][2]["passes"] == 14
    assert result["widths"][2]["failures"] == 1
    assert result["widths"][2]["unresolved"] == 1
    assert result["runs"][2]["unresolved_cases"] == [r.attempts[0].case]
    assert result["runs"][2]["comparison_exclusions"] == ["limit"]
    assert result["comparisons"][1]["resolved"] == 8
    assert result["simulated_validator_retries"]["complete_seeds"] == []


def test_sensitivity_and_attempt_latency():
    rs = blocks()
    case = rs[2].attempts[0].case
    rs[2].attempts[0].status = "fail"
    rs[2].attempts[0].metrics["validated_s"] = None
    r = width.report(rs)
    c = r["comparisons"][1]
    assert c["leave_one_seed_out"] == [{"omitted": 401, "delta_pp": None}]
    assert c["timing"]["loaded"]["attempt_latency"] == {
        "observed": 15,
        "missing": 1,
        "p50_s": 10,
        "p95_s": 10,
    }
    assert c["timing"]["leave_one_seed_out"] == [{"omitted": 401, "saving_pct": None}]
    other = blocks(seed=402)
    for run in other:
        if run.settings["concurrency"] == 4:
            run.duration_s = 40
    c = width.report(rs + other)["comparisons"][1]
    assert c["by_seed"]["401"]["loss"] == 1
    assert c["delta_pp"] == -100 / 32
    assert c["leave_one_seed_out"] == [
        {"omitted": 401, "delta_pp": 0},
        {"omitted": 402, "delta_pp": -100 / 16},
    ]
    assert next(x["delta_pp"] for x in c["leave_one_case_out"] if x["omitted"] == case) == 0
    assert [x["saving_pct"] for x in c["timing"]["leave_one_seed_out"]] == [50, 75]


def test_panel_times_only_on_control_marker(tmp_path):
    import os

    from maxbrrr import _pi_child

    work = tmp_path / "work"
    control = tmp_path / "control"
    work.mkdir()
    control.mkdir()
    f = work / "file"
    f.write_text("unchanged")
    os.utime(f, (1600000000, 1600000000))
    (work / "panel-fixture-v1").touch()
    _pi_child._prepare_fixture(control, work)
    assert f.stat().st_mtime == 1600000000
    (control / "panel-fixture-v1").touch()
    _pi_child._prepare_fixture(control, work)
    assert f.stat().st_mtime == work.stat().st_mtime == 946684800
    assert f.read_text() == "unchanged"


@pytest.mark.parametrize(
    ("panel", "suite", "grader"),
    [
        ("width-app", "application", "application-v2"),
        ("width-repository", "repository", "repository-v1"),
    ],
)
def test_extended_panels_match_scored_fixtures(panel, suite, grader):
    rs = blocks(panel)
    with pytest.raises(ValueError, match="grader"):
        width.report(rs)
    assert [r.settings["concurrency"] for r in rs] == [1, 2, 2, 1]
    assert set(next(width.schedule(panel, 401, 1))["groups"][0]) <= set(tasks.SUITES[suite])
    for r in rs:
        r.settings["grader"] = grader
        assert {a.case: a.fixture for a in r.attempts} == {
            a.case: a.fixture for a in tasks.select(Path("."), suite, None, 1)
        }
        assert parallel.valid_queue(r)
        artifacts = list(runner.artifacts(r))
        assert any(p.endswith("/first.wire.json") for p in artifacts)
        assert any(p.endswith("/after.jpg") for p in artifacts) == (panel == "width-app")
    result = width.report(rs)
    assert result["comparisons"][0]["resolved"] == 2 * len(tasks.SUITES[suite])
    assert all(v["estimates"] for v in result["simulated_validator_retries"]["strategies"])
    with pytest.raises(ValueError):
        parallel.plan(Path("."), panel, 4, 401)


def test_deployment_contrast(tmp_path):
    a, b = blocks(), blocks()
    for r in b:
        r.evidence["launch_id"] = "other"
        r.duration_s /= 2
        r.attempts[0].outcomes["initial_request_hash"] = digest("different template")
    for r in b[2:4]:
        r.attempts[0].status = "fail"
    c = width.compare(a, b)["comparisons"][2]
    assert c["quality"]["loss"] == 2
    assert c["initial_requests"] == {"same": 14, "different": 2, "missing": 0}
    assert c["timing"]["break_even_extra_s_per_net_miss"] == 10
    assert c["timing"]["candidate"]["passes"] == 14
    args = ["width", "compare", "--archive", str(tmp_path)]
    for key, rs in (("--reference", a), ("--candidate", b)):
        for r in rs:
            history.finish(tmp_path, r)
            args.extend((key, r.id))
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["comparisons"][2] == c
    with pytest.raises(ValueError):
        width.compare(a, b[:-1])
    with pytest.raises(ValueError):
        width.compare(a, a)
    for r in b:
        r.settings["top_p"] = 0.95
    with pytest.raises(ValueError, match="sampler"):
        width.compare(a, b)
    for r in b:
        r.settings.pop("top_p")
        r.evidence["input_digest"] = digest(2)
    with pytest.raises(ValueError, match="frozen inputs"):
        width.compare(a, b)
