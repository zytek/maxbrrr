"""Portable offline campaign, uncertainty and evidence tests."""

import json

import httpx
import pytest
from typer.testing import CliRunner

from spark_eval import campaign, config, history, reliability, repeats
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run, digest


def sample(key, side="A", i=1):
    return Run(
        id=key,
        profile=side,
        model="demo",
        engine="generic",
        evaluator="rev",
        protocol="task-v1",
        settings={"seed": 100 + i, "seed_override": True, "timeout_s": 60},
        change=side + "1",
        ended="now",
        duration_s=5,
        attempts=[Attempt(case=f"case{j}", fixture=f"hash{j}", status="pass") for j in range(5)],
    )


def invoke(root, *args, code=0):
    result = CliRunner().invoke(
        app, ["--root", str(root), "campaign", *args], catch_exceptions=False
    )
    assert result.exit_code == code, result.output
    return result.output.strip()


def test_campaign_reconcile_retry_and_tamper(tmp_path):
    a = sample("a")
    a.attempts[0].status = "fail"
    for r in (
        sample("pa"),
        sample("pb", "B"),
        a,
        sample("retry"),
        sample("b", "B"),
        sample("b2", "B", 2),
    ):
        history.finish(tmp_path, r)
    name = invoke(tmp_path, "create", "pa", "pb", "--count", "2", "--seeded")
    invoke(tmp_path, "create", "pa", "pb", "--count", "2", "--seeded", code=2)
    assert "Next outstanding slot · A1" in invoke(tmp_path, "status", name)
    invoke(tmp_path, "record", name, "A1", "pa", code=2)
    invoke(tmp_path, "record", name, "A1", "b", code=2)
    invoke(tmp_path, "record", name, "A1", "a")
    invoke(tmp_path, "record", name, "A1", "retry", code=2)
    invoke(tmp_path, "record", name, "A1", "retry", "--retry-of", "b", code=2)
    invoke(tmp_path, "record", name, "A1", "retry", "--retry-of", "a")
    invoke(tmp_path, "record", name, "B1", "b2", code=2)
    invoke(tmp_path, "record", name, "B1", "b")
    out = invoke(tmp_path, "status", name)
    assert "Excluded retry retry of a" in out and "Passed 4/10" in out
    assert "Next outstanding slot · B2" in out and "Paired statistics withheld" in out
    invoke(tmp_path, "record", name, "B2", "b2")
    assert "Next outstanding slot · A2" in invoke(tmp_path, "status", name)
    a.duration_s = 2
    (tmp_path / "results/a.json").write_text(a.model_dump_json())
    invoke(tmp_path, "status", name, code=2)


def test_campaign_unseeded_and_launch_consistency(tmp_path):
    for r in (
        sample("pa"),
        sample("pb", "B"),
        sample("a"),
        sample("b", "B"),
        sample("changed", "B"),
    ):
        r.settings.pop("seed")
        r.evidence.update(input_digest="a" * 64, launch_id="launch")
        if r.id == "changed":
            r.settings["build"] = "changed"
        history.finish(tmp_path, r)
    name = invoke(tmp_path, "create", "pa", "pb")
    invoke(tmp_path, "record", name, "A1", "a")
    assert "--unseeded --inputs a" in invoke(tmp_path, "status", name)
    invoke(tmp_path, "record", name, "B1", "b", code=2)
    invoke(tmp_path, "record", name, "B1", "changed", code=2)
    plan = campaign.folder(tmp_path, name) / "plan.json"
    plan.write_text(json.dumps({**json.loads(plan.read_text()), "count": 7}))
    invoke(tmp_path, "status", name, code=2)


def test_endpoint_check_is_get_only(tmp_path, monkeypatch):
    (tmp_path / "profiles").mkdir()
    profile = config.Profile(url="http://localhost/v1", model="demo")
    (tmp_path / "profiles/A.toml").write_text('url="http://localhost/v1"\nmodel="demo"\n')
    for r in (sample("pa"), sample("pb", "B")):
        r.settings = config.settings(profile, False, 60)
        history.finish(tmp_path, r)
    calls = []

    def reply(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"data": [{"id": "demo" if len(calls) == 1 else "other"}]})

    monkeypatch.setattr(
        config, "client", lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(reply))
    )
    name = invoke(tmp_path, "create", "pa", "pb")
    assert "launch unverified" in invoke(tmp_path, "check", name)
    invoke(tmp_path, "check", name, code=2)
    assert calls == [("GET", "/v1/models")] * 2


def test_cluster_bootstrap_retry_and_precision():
    a = [sample(f"a{i}", i=i) for i in range(5)]
    b = [sample(f"b{i}", "B", i) for i in range(5)]
    for i, r in enumerate(a):
        if i < 4:
            r.attempts[0].status = "fail"
        b[i].attempts[1].status = "fail"
    out = repeats.render([a, b])
    assert out == repeats.render([a, b])
    assert "win 4 · loss 5 · both pass 16" in out and "5 task clusters" in out
    assert "Pass-rate change -4.00 pp" in out
    assert "95% task-cluster bootstrap" in out and "independent runs" in out
    assert "pass@2 88.0% · all 2 pass 80.0%" in out
    assert "pass@5 100.0% · all 5 pass 80.0%" in out
    b[0].attempts[0].status = "error"
    out = repeats.render([a, b])
    assert "unresolved 1" in out and "Interval withheld" in out
    assert "bootstrap" not in out
    assert "Paired statistics withheld" in repeats.render([a, list(reversed(b))])


def test_frozen_inputs_take_precedence_and_trials_cluster():
    a, b = sample("a"), sample("b", "B")
    for r in (a, b):
        r.evidence.update(launch_id=r.id, input_digest=digest(r.id))
        r.attempts += [x.model_copy(update={"trial": 2}) for x in r.attempts]
    a.attempts[0].status = "fail"
    assert "Paired statistics withheld" in repeats.render([[a], [b]])
    b.evidence["input_digest"] = a.evidence["input_digest"]
    out = repeats.render([[a], [b]])
    assert "5 task clusters" in out and "+10.00 pp" in out
    b.conflicts = ["reasoning"]
    assert "Interval withheld" in repeats.render([[a], [b]])


@pytest.mark.parametrize(
    ("error", "checks", "expected"),
    [
        ("requirements", {"answer_format": False, "all_defects": False}, "answer format"),
        ("requirements", {"edit_scope": False, "answer_format": False}, "edit scope"),
        ("grader_timeout", {}, "evaluation environment"),
        ("pi_timeout", {}, "budget"),
        ("invalid_response", {"arguments": False}, "tool arguments"),
        ("pi_transport", {}, "inference transport"),
        ("secret_label", {}, "unknown"),
    ],
)
def test_failure_evidence(error, checks, expected):
    r = sample("one")
    a = r.attempts[0]
    a.status = "error" if error.startswith("grader") else "fail"
    a.error = error
    a.checks = checks
    before = r.model_dump()
    out = "\n".join(reliability.diagnostics([r]))
    assert expected in out and "secret_label" not in out and "one/case0.1" in out
    assert expected in history.report(r)
    assert before == r.model_dump()


def test_failure_export_filters_private_fields(tmp_path):
    r = sample("record")
    a, b = r.attempts[:2]
    a.status = "fail"
    a.error = "pi_timeout"
    a.metrics = {"timeout_open_tests_v1": 1, "private_number": 37}
    a.outcomes = {"detail": "private_detail"}
    b.status = "error"
    b.error = "transport_error"
    history.finish(tmp_path, r)
    args = ["--root", str(tmp_path), "failures", r.id]
    runner = CliRunner()
    result = runner.invoke(app, [*args, "--as-json"], catch_exceptions=False)
    assert "private" not in result.output
    rows = json.loads(result.output)["non_passes"]
    assert len(rows) == 2 and rows[1]["category"] == "inference transport"
    assert rows[1]["observations"]["timeout_open_tests_v1"] is None
    assert "timeout_open_tests_v1 · 1/1" in runner.invoke(app, args).output
    assert runner.invoke(app, [*args, r.id]).exit_code == 2


def test_repeated_launch_and_seed_guardrails():
    group = [sample(f"r{i}", i=i) for i in range(5)]
    for r in group:
        r.evidence["launch_id"] = "one"
    group[0].attempts[0].status = "fail"
    assert "shared launches" in repeats.render([group])
    a, b = sample("a"), sample("b", "B", 2)
    a.attempts[0].status = "fail"
    for r in (a, b):
        r.evidence.update(input_digest=digest("shared"), launch_id=r.id)
    assert "Interval withheld" in repeats.render([[a], [b]])
    b.settings["seed"] = 101
    b.attempts[0].status = "fail"
    assert "no between-task variation" in repeats.render([[a], [b]])
