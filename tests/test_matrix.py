"""Offline cross-deployment report and evidence boundaries."""

import pytest
from typer.testing import CliRunner

from maxbrrr import history, matrix
from maxbrrr.cli import app
from maxbrrr.domain import Attempt, Run


def row(i=1, **observed):
    run = Run(
        id=f"sample-{i}",
        model="model",
        engine="ninfer",
        evaluator="sha",
        protocol="repository-hard-v1",
        profile=f"config-{i}",
        settings={
            "timing": "pi-json-v1",
            "target": f"machine-{i}",
            "seed": 123,
            "grader": "repository-hard-v1",
        },
        evidence={
            "input_digest": "a" * 64,
            "review_digest": "b" * 64,
            "launch_id": "reviewed",
            "preflight": "verified",
        },
        attempts=[
            Attempt(
                case="a",
                fixture="task-a",
                status="pass",
                metrics={
                    "functional_pass": 1,
                    "test_quality": 1,
                    "reasoning_tokens": 10,
                    "output_tokens": 30,
                    "phase_version": 1,
                    "phase_answer_s": 4,
                    "first_useful_s": 0.1,
                    "first_visible_s": 7,
                },
            ),
            Attempt(
                case="b",
                fixture="task-b",
                status="fail",
                metrics={
                    "functional_pass": 1,
                    "test_quality": 0,
                    "reasoning_tokens": 0,
                    "output_tokens": 20,
                    "phase_version": 1,
                    "phase_answer_s": 6,
                },
            ),
        ],
        duration_s=20,
        ended="2026-01-02T03:04:05+00:00",
    )
    return matrix.Row(
        i, run, dict(status="observed", issues=[], memory_source="operator", **observed)
    )


def report(*rows):
    return "\n".join(matrix._report(list(rows)))


def test_pareto_exposes_ties_cost_vs_correctness_and_memory_tradeoff():
    rows = [row(i, peak_mib=peak) for i, peak in enumerate((800, 500, 700, 800), 1)]
    rows[1].run.duration_s = 30
    rows[2].run.attempts[1].status = "pass"
    rows[2].run.attempts[1].metrics["test_quality"] = 1
    rows[2].run.duration_s = 45
    md = report(*rows)
    assert "lower campaign wall time · #1, #3, #4\n" in md
    assert "lower serving-host peak memory · #1, #2, #3, #4" in md
    assert "| 1 | 1/2 | 0 | 2/2 | 1/2 | 20 | 50 | 10 | 20 | 50 |" in md
    assert "| 3 | 2/2 | 0 | 2/2 | 2/2 | 45 | 50 | 10 | 22.5 | 25 |" in md
    assert "| 1 | 0.1 (1) | 7 (1) | — | — | — | — | 5 (2) | — |" in md
    rows[0].deployment["memory_source"] = "local"
    assert "Memory frontier unavailable" in report(*rows)


def test_observed_only_energy_and_counter_based_engine_rates():
    a, b = (row(i, energy_j=80, energy_scope="system") for i in (1, 2))
    a.run.machine.update(
        engine_status="ok",
        engine_computed_prefill_tokens=500,
        engine_execution_prefill_s=0.5,
        engine_decode_tokens=200,
        engine_execution_decode_s=4,
    )
    b.run.machine.update(a.run.machine, engine_counter_reset=True)
    assert "| 20 | 50 | 80 | system |" in report(a)
    for reason in (
        "engine_counter_reset",
        "engine_unreachable",
        "engine_restarted",
        "engine_ambiguous_series",
    ):
        b.run.machine = dict(a.run.machine, **{reason: True})
        md = report(a, b)
        assert "| 1 | 1000 | 50 | — | — | — |" in md
        assert "| 2 | — | — | — | — | — |" in md
    b.deployment["energy_scope"] = "accelerator"
    md = report(a, b)
    assert "Energy costs withheld" in md
    assert "| 20 | 50 | — | system |" in md
    b.deployment.update(status="incident", energy_scope="system")
    assert "Energy costs withheld" in report(a, b)
    assert "deployment incident" in report(a, b)


@pytest.mark.parametrize("state", ["error", "interrupted", "running", "pending", "fail"])
def test_missing_verdict_and_unresolved_or_failed_plan(state):
    a = row(1, energy_j=1000, energy_scope="system")
    a.run.attempts[0].status = state
    a.run.attempts[0].metrics = {}
    md = report(a, row(2))
    assert "1/1 (+1 unknown) | 0/1 (+1 unknown) | 20 | — | — | — | — | — | system" in md
    assert "Descriptive only" in md
    assert "Pareto frontier" not in md


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda r: r.settings.update(purpose="validation"), "validation only"),
        (lambda r: r.settings.update(seed=987), "different seed"),
        (lambda r: r.settings.update(shared_runner="lima-pair-v1"), "paired and solo"),
        (lambda r: r.settings.update(harness="numbered"), "different harness"),
        (lambda r: r.evidence.pop("review_digest"), "review or launch unverified"),
        (lambda r: r.evidence.pop("input_digest"), "missing frozen inputs"),
        (lambda r: r.evidence.update(input_digest="e" * 64), "different frozen inputs"),
        (lambda r: r.attempts.pop(), "1 matches"),
        (lambda r: setattr(r.attempts[0], "fixture", "revised"), "1 matches"),
        (lambda r: r.conflicts.append("sensitive"), "profile conflicts"),
        (lambda r: r.machine.update(service_oom=True), "service_oom"),
        (lambda r: setattr(r, "interrupted", True), "incomplete"),
    ],
)
def test_mixed_or_unverified_runs_are_descriptive(change, reason):
    a, b = row(1), row(2)
    change(b.run)
    md = report(a, b)
    assert "Descriptive only" in md
    assert "Pareto frontier" not in md
    assert reason in md
    assert "sensitive" not in md


def test_paired_runs_require_same_pair_and_overlap():
    a, b = row(1), row(2)
    for x in (a, b):
        x.run.settings.update(shared_runner="lima-pair-v1")
        x.run.change = "pair-1"
    assert "Pareto frontier" in report(a, b)
    b.run.change = "pair-2"
    assert "unconfirmed shared run" in report(a, b)
    b.run.change = "pair-1"
    b.run.ended = "2026-01-02T03:05:05+00:00"
    assert "unconfirmed shared run" in report(a, b)


def test_applications_are_compared_within_mode():
    a, b = row(1), row(2)
    for r in (a.run, b.run):
        r.settings["grader"] = "application-v1"
        for attempt in r.attempts:
            attempt.metrics["input_tokens"] = 200
    a.run.protocol = b.run.protocol = "application-v1"
    assert "Pareto frontier" in report(a, b)
    b.run.protocol = "application-single-v1"
    b.run.settings["timing"] = "sse-read-v2"
    b.run.attempts[0].metrics["visible_s"] = 3
    assert "Descriptive only" in report(a, b)
    a.run.protocol = b.run.protocol
    a.run.settings["timing"] = b.run.settings["timing"]
    assert "Pareto frontier" in report(a, b)
    assert "3 (1)" in report(a, b)
    b.run.attempts[0].metrics["input_tokens"] = 100
    assert "input_tokens_changed" in report(a, b)


def test_matrix_offline_cli_sanitizes_and_preserves_history(tmp_path):
    def cli(*args):
        return CliRunner().invoke(app, ["--root", str(tmp_path), "matrix", *args])

    for i in range(1, 4):
        r = row(i).run
        r.settings.update(target="<img src=https://private>", url="https://private/apikey")
        r.machine.update(host_id="private", server_ip="private")
        r.evidence["launch_id"] = "private"
        history.atomic(tmp_path / "results" / f"{r.id}.json", r.model_dump_json())
    args = ["sample-1", "sample-2", "sample-3"]
    expected = cli(*args)
    assert expected.exit_code == 0, expected.output
    assert "sample-3" in expected.output
    assert "private" not in expected.output
    html, md = tmp_path / "view.html", tmp_path / "view.md"
    out = ["--html", str(html), "--markdown", str(md)]
    assert cli(*args, *out).exit_code == 0
    assert md.read_text() == expected.output
    page = html.read_text()
    assert "default-src 'none'" in page and "width:50.000%" in page and "<table>" in page
    assert all(unsafe not in page for unsafe in ("private", "<script", "<img", "https://"))
    assert cli(*args, *out).exit_code != 0
    assert cli(*args, "--html", str(tmp_path / "results" / "sample-1.json")).exit_code != 0
    assert cli("sample-1").exit_code != 0
    assert cli("sample-1", "sample-1").exit_code != 0
    assert cli("sample-1", "../other").exit_code != 0
    assert cli(*args).output == expected.output
    assert sorted(p.name for p in tmp_path.iterdir()) == ["results", "view.html", "view.md"]


def test_journey_cost_and_chart_require_four_successful_stages():
    a, b = row(1), row(2)
    for n in (a, b):
        n.run.protocol = "journey-v1"
        for name in ("third", "fourth"):
            n.run.attempts.append(
                Attempt(case=name, fixture=name, status="pass", metrics={"output_tokens": 10})
            )
    a.run.attempts[1].status = "pass"
    md = report(a, b)
    assert "| 1 | 1/1 |" in md and "| 20 | 70 | — | 20 | 70 |" in md
    assert "| 2 | 0/1 |" in md and "| 20 | 70 | — | — | — |" in md
    assert "Descriptive only" in md
    assert "75.0%" not in matrix._html([a, b], md)


def test_contradictory_evidence_and_unversioned_phases_are_excluded():
    a, b = row(1), row(2)
    b.deployment.update(status="incomplete", issues=["unexpected_manifest_sha256"])
    b.run.attempts[0].metrics.pop("phase_version")
    b.run.attempts[1].metrics["phase_version"] = 2
    md = report(a, b)
    assert "contradictory deployment evidence" in md and "Descriptive only" in md
    assert md.count("5 (2)") == 1


def test_speed_queues_use_observed_overlap_without_agent_preflight(tmp_path):
    a, b = row(1), row(2)
    for n in (a, b):
        r = n.run
        r.protocol = "parallel-speed-v1"
        r.settings = {"timing": "sse-read-v2", "concurrency": 2}
        r.evidence.pop("preflight")
        r.evidence["client_peak"] = 2
        for attempt in r.attempts:
            attempt.status = "pass"
            attempt.metrics.update(requests=1, input_tokens=100)
        n.deployment = matrix.deployment.summary(tmp_path, r)
    assert "Pareto frontier" in report(a, b)
    b.run.settings.pop("concurrency")
    assert "missing queue width" in report(a, b)


def test_recipe_changes_are_visible_in_tables_and_comparisons():
    from maxbrrr import repository_budget

    a, b = row(1), row(2)
    a.run.settings.update(repository_budget.resolve("xhigh").settings(), reasoning="xhigh")
    a.run.evidence.update(
        thinking_budget=13927,
        baseline_dry_multiplier=0.8,
        recipe_dry_multiplier=0.0,
        dry_change_reason="exact-copy-regression",
    )
    for text in (report(a, b), history.compare(a.run, b.run), history.report(a.run)):
        assert "Recipe changes" in text
        assert "13,927" in text and "24,576" in text and "32,768" in text
        assert "0.8 → 0.0" in text and "exact-copy failures" in text
        assert "Server enforcement unverified" in text
