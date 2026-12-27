import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from spark_eval import coding, history, replay, sessions, tasks
from spark_eval.domain import Run, digest, utc

ROOT = Path(__file__).parents[1]


def make(root, name, key, suite="full", build="base", width=1):
    if not (root / "fixtures").exists():
        (root / "fixtures").symlink_to(ROOT / "fixtures")
    jobs = (
        sessions.plan()
        if suite == "sessions"
        else tasks.select(root, "agent" if width > 1 else suite, None, 4 if width > 1 else None)
    )
    r = Run(
        id=name,
        profile="pi",
        model="model",
        engine="example",
        evaluator="1",
        protocol=suite + "-v1",
        attempts=jobs,
        settings={"timing": "pi-json-v1", "timeout_s": 300},
        evidence={
            "review_digest": digest(build),
            "preflight": "verified",
            "launch_id": "launch-" + str(key % 2),
        },
        duration_s=80,
        ended=utc(),
    )
    if suite == "screen":
        r.settings.update(concurrency=1, pi_output_limit=16384)
    if width > 1:
        r.settings["concurrency"] = width
        r.evidence["client_peak"] = width
    bundle = replay.Bundle(entropy=digest(key), contract=replay._contract(r))
    r.evidence["input_digest"] = digest(bundle.model_dump())
    history.atomic(root / ".local" / "replay" / (name + ".json"), bundle.model_dump_json())
    for a in r.attempts:
        a.status = "pass"
        if suite == "screen":
            a.cache, a.cap = "fresh", 16384
        a.metrics = {"validated_s": 5}
        a.checks = (
            {"answer": True, "tools": True, "isolated": True}
            if suite == "sessions"
            else {k: True for k in coding._checks(tasks.fixtures(root)[a.case])}
        )
    save(root, r)
    return r


def save(root, r):
    history.atomic(root / "results" / (r.id + ".json"), r.model_dump_json())


def campaign(root, prefix):
    return [make(root, prefix + str(i), i, build=prefix) for i in range(5)] + [
        make(root, prefix + "s", 5, "sessions", prefix),
        make(root, prefix + "c", 6, "confirmation", prefix),
    ]


def invoke(root, *args):
    return CliRunner().invoke(coding.app, list(args), obj=root)


def propose(root, runs):
    result = invoke(
        root,
        "propose",
        "interactive-c1",
        *[r.id for r in runs[:-2]],
        "--session",
        runs[-2].id,
        "--confirmation",
        runs[-1].id,
        "--reason",
        "tested",
    )
    assert result.exit_code == 0, (result.exception, result.output)
    return result.output.split()[1].rstrip(".")


def test_select_upgrade_restore(tmp_path):
    base = campaign(tmp_path, "a")
    key = propose(tmp_path, base)
    path = tmp_path / "baselines/coding-interactive-c1-overall.json"
    assert not path.exists()
    assert invoke(tmp_path, "promote", key).exit_code == 0
    assert invoke(tmp_path, "promote", key).exit_code != 0
    new = campaign(tmp_path, "b")
    result = invoke(tmp_path, "compare", *[r.id for r in new[:-2]], "--baseline", "interactive-c1")
    assert result.exit_code == 0, (result.exception, result.output)
    assert "5 matched repeats" in result.output
    assert invoke(tmp_path, "promote", propose(tmp_path, new)).exit_code == 0
    assert invoke(tmp_path, "promote", propose(tmp_path, base)).exit_code == 0
    records = json.loads(path.read_text())
    assert records[2]["proposal"]["previous"] == records[1]["id"]
    assert records[0]["proposal"]["runs"] == records[2]["proposal"]["runs"]


def test_stale_proposal(tmp_path):
    runs = campaign(tmp_path, "a")
    key = propose(tmp_path, runs)
    runs[1].duration_s = 55
    save(tmp_path, runs[1])
    assert invoke(tmp_path, "promote", key).exit_code != 0
    assert not (tmp_path / "baselines").exists()


def test_equal_score_hides_loss(tmp_path):
    a = campaign(tmp_path, "a")
    b = campaign(tmp_path, "b")
    for run, index in [(a[0], 0), (b[0], 1)]:
        run.attempts[index].status = "fail"
        run.attempts[index].checks["edit_scope"] = False
        save(tmp_path, run)
    report, problems = coding.comparison(a[:-2], b[:-2][::-1])
    assert "95% task-cluster bootstrap" in report and "Reference diagnostics" in report
    assert "Net change on resolved pairs +0" in report and "scope × 1" in report
    assert problems and "go-cancellation-fix" in problems[0]
    assert invoke(tmp_path, "promote", propose(tmp_path, a)).exit_code == 0
    with pytest.raises(ValueError, match="new losses"):
        coding._propose(
            tmp_path, "interactive-c1", [r.id for r in b[:-2]], "bs", "bc", "upgrade", False
        )


def test_invalid_evidence(tmp_path):
    runs = campaign(tmp_path, "a")

    def check():
        coding._check(tmp_path, "interactive-c1", runs[:-2], *runs[-2:])

    runs[-2].attempts[0].checks["isolated"] = False
    with pytest.raises(ValueError, match="integrity"):
        check()
    runs[-2].attempts[0].checks["isolated"] = True
    runs[0].machine["service_oom"] = True
    with pytest.raises(ValueError, match="verified"):
        check()
    runs[0].machine.clear()
    for r in runs:
        r.evidence["launch_id"] = "one"
    with pytest.raises(ValueError, match="launches"):
        check()
    runs[0].evidence["launch_id"] = "two"
    (tmp_path / ".local/replay/a0.json").unlink()
    with pytest.raises(ValueError, match="altered"):
        check()


def test_queue_cost_and_missing_pair(tmp_path):
    a, b = [make(tmp_path, name, 1, "parallel-agent", width=2) for name in ["x", "y"]]
    b.duration_s = 60
    b.attempts[0].status = "fail"
    text, problems = coding.comparison([a], [b])
    assert "11/12 strict · 5.45 s/pass" in text and problems
    b.evidence["input_digest"] = digest(2)
    assert "Unpaired workloads" in coding.comparison([a], [b])[1][0]
    with pytest.raises(ValueError, match="distinct"):
        coding.comparison([a, a.model_copy(update={"id": "more"})], [b])


def test_journey_cost_charges_one_complete_sequence(tmp_path):
    r = make(tmp_path, "x", 1)
    r.protocol = "journey-v1"
    r.attempts = r.attempts[:4]
    r.duration_s = 120
    for a in r.attempts:
        a.status = "pass"
    assert coding._summary([r])[1] == 120
    r.attempts[-1].status = "fail"
    assert coding._summary([r])[1] is None
    assert "0/1 strict passes" in history.report(r)


def test_late_service_incident_blocks_promotion(tmp_path, monkeypatch):
    from spark_eval import sidecar

    runs = campaign(tmp_path, "a")
    key = propose(tmp_path, runs)
    monkeypatch.setattr(sidecar, "issues", lambda root, r: ["oom"] if r.id == runs[0].id else None)
    result = invoke(tmp_path, "promote", key)
    assert result.exit_code != 0 and "oom" in result.output
    assert not (tmp_path / "baselines/coding-interactive-c1-overall.json").exists()


def test_pilot_calibrates_reused_screen_inputs_separately(tmp_path):
    a = make(tmp_path, "a", 1, "screen")
    b = make(tmp_path, "b", 1, "screen")
    c = make(tmp_path, "c", 1, "screen", build="update")
    b.duration_s = 100
    c.attempts[0].status = "fail"
    for r in (b, c):
        save(tmp_path, r)
    res = invoke(tmp_path, "pilot", a.id, b.id, c.id)
    assert res.exit_code == 0, res.output
    assert "20.00–25.00 s/pass" in res.output
    assert "3/4" in res.output
    assert "No promotion decision" in res.output
    assert invoke(tmp_path, "pilot", "a", "a").exit_code != 0
    assert invoke(tmp_path, "pilot", "a", "c").exit_code != 0
    d = make(tmp_path, "d", 2, "screen")
    assert invoke(tmp_path, "pilot", "a", "b", d.id).exit_code != 0


def test_pilot_unresolved_never_looks_faster(tmp_path):
    a = make(tmp_path, "a", 1, "screen")
    b = make(tmp_path, "b", 1, "screen")
    b.attempts[-1].status = "error"
    b.attempts[-1].error = "pi_transport"
    save(tmp_path, b)
    res = invoke(tmp_path, "pilot", a.id, b.id)
    assert res.exit_code == 0, res.output
    assert "Control cost range" not in res.output
    assert "unresolved jobs exclude cost" in res.output


def test_report_distinguishes_unresolved_from_deadlines(tmp_path):
    r = make(tmp_path, "one", 1, "screen")
    a = r.attempts[0]
    a.status, a.error = "error", "pi_transport"
    text = history.report(r)
    assert "1 unresolved" in text and "— wall seconds per pass" in text
    a.status, a.error = "fail", "pi_timeout"
    a.metrics.update(timeout_open_tools_v1=1, timeout_open_tests_v1=1, timeout_oldest_open_s_v1=42)
    text = history.report(r)
    assert "26.67 wall seconds per pass" in text and "oldest open at exit 42 s" in text


def test_control_request_drift_and_partial_probes(tmp_path):
    a = make(tmp_path, "one", 1, "screen")
    b = make(tmp_path, "two", 1, "screen")
    a.attempts[0].outcomes["initial_request_hash"] = digest(1)
    b.attempts[0].outcomes["initial_request_hash"] = digest(2)
    save(tmp_path, a)
    save(tmp_path, b)
    assert "Initial control requests differ" in invoke(tmp_path, "pilot", a.id, b.id).output
    b.attempts[0].outcomes = a.attempts[0].outcomes
    b.evidence.update(probe_passes=4, probe_results="edit-a invalid_response")
    b.attempts[0].checks["regression_test"] = False
    b.attempts[0].outcomes["go_regression_v1"] = "original_timeout"
    b.attempts[0].status = "fail"
    save(tmp_path, b)
    text = invoke(tmp_path, "pilot", a.id, b.id).output
    assert "4/6" in text and "edit-a invalid_response" in text
    assert "behavior passed, regression test failed (original_timeout)" in text


def test_pilot_checks_actual_jobs_and_launch(tmp_path):
    a, b = [make(tmp_path, name, 1, "screen") for name in ("a", "b")]
    for run in (a, b):
        run.evidence.pop("launch_id")
        save(tmp_path, run)
    text = invoke(tmp_path, "pilot", "a", "b").output
    assert "review or launch unverified" in text and "Control cost range" not in text
    for run in (a, b):
        run.attempts.pop()
        save(tmp_path, run)
    assert "screen plan" in invoke(tmp_path, "pilot", "a", "b").output


def test_efficiency_withholds_ratios_when_a_review_is_pending(tmp_path):
    from spark_eval import efficiency

    a = make(tmp_path, "a", 1, "screen")
    for job in a.attempts:
        job.metrics.update(output_tokens=9, reasoning_tokens=6, elapsed_s=3)
    a.attempts[-1].status = "error"
    cells = efficiency.table(efficiency.cohorts(a)).splitlines()[-1].split("|")
    assert [s.strip() for s in cells[4:7]] == ["12", "36", "24"]
    assert [s.strip() for s in cells[9:12]] == ["—"] * 3
    assert coding._summary([a])[1] is None


def test_bundle_cost_uses_whole_queue_and_pairs_by_digest(tmp_path):
    left, right = [
        [make(tmp_path, f"{arm}{i}", i, "parallel-agent", width=4) for i in range(3)]
        for arm in "ab"
    ]
    for i, (x, y) in enumerate(zip(left, right, strict=True)):
        x.settings["seed"] = y.settings["seed"] = i
        x.duration_s = [30, 60, 90][i]
        y.duration_s = [15, 60, 120][i]
    # The first queue costs half as long but produces only half as many passes.
    for a in right[0].attempts[:6]:
        a.status, a.error = "fail", "pi_timeout"
        a.metrics["validated_s"] = 300
    text, _ = coding.comparison(left, right[::-1])
    assert "0 cheaper, 1 costlier, 2 tied" in text
    # Without pair 3 the cost is 75/18 vs 90/24. Without pair 2 it is 135/18 vs 120/24.
    assert "Leave-one-bundle-out cost change +11.1% to +50.0%" in text
    right[1].settings["seed"] = 99
    text, _ = coding.comparison(left, right)
    assert "requested seed mismatch" in text and "Bundle cost sensitivity unavailable" in text
    assert "Leave-one-bundle-out" not in text


def test_bundle_cost_bounds_require_real_pending_evidence(tmp_path):
    left, right = [[make(tmp_path, f"{arm}{i}", i, "screen") for i in range(2)] for arm in "ab"]
    for r in (left[0], right[0]):
        a = r.attempts[1]
        a.status, a.error = "error", "adjudication_pending"
        a.answer_hash = digest(123)
        a.metrics["review_pending"] = 1
        a.checks["no_pending"] = False
    text, issues = coding.comparison(left, right)
    assert "s/pass unavailable" in text and "No comparable cost per success" in issues
    assert "1 tied, 1 uncertain" in text
    assert "pending reviews resolve either way -12.5% to +14.3%" in text
    assert "Leave-one-bundle-out cost change -25.0% to +33.3%" in text
    a.answer_hash = None
    assert "Bundle cost sensitivity unavailable" in coding.comparison(left, right)[0]
    a.answer_hash = digest(123)
    a.error = "pi_transport"
    assert "Bundle cost sensitivity unavailable" in coding.comparison(left, right)[0]


def test_bundle_cost_does_not_drop_invalid_or_zero_success_pairs(tmp_path, monkeypatch):
    left, right = [[make(tmp_path, f"{arm}{i}", i, "screen") for i in range(2)] for arm in "ab"]
    for a in right[0].attempts:
        a.status, a.error = "fail", "pi_timeout"
    text, _ = coding.comparison(left, right)
    assert "1 undefined" in text
    assert "Leave-one-bundle-out cost change unavailable with zero passes" in text
    right[1].interrupted = True
    assert "Bundle cost sensitivity unavailable" in coding.comparison(left, right)[0]
    right[1].interrupted = False
    assert "Bundle cost sensitivity unavailable" in coding.comparison(left, right[:1])[0]
    monkeypatch.setattr(coding.sidecar, "issues", lambda root, r: ["oom"] if r.id == "b0" else None)
    assert "Bundle cost sensitivity unavailable" in coding.comparison(left, right, root=tmp_path)[0]


@pytest.mark.parametrize("name", ["example", "schema", "numbered"])
def test_harness_coverage_is_per_eligible_job_and_modified_request(tmp_path, name):
    r = make(tmp_path, "one", 1, "screen")
    assert not coding._issues(r)
    r.settings.update(harness=name, harness_digest=digest(name))
    issue = "missing or partial harness exposure"
    assert issue in coding._issues(r)
    for a in r.attempts:
        eligible = int(name == "numbered" or a.case.endswith(("-clean", "-review")))
        a.metrics.update(
            harness_eligible=eligible,
            harness_offered=2 * eligible,
            harness_validated=2 * eligible,
            numbered_reads=1,
        )
    assert not coding._issues(r)
    treated = r.attempts[1]
    treated.metrics["harness_validated"] = 1
    assert issue in coding._issues(r)
    treated.metrics.update(harness_validated=0, harness_offered=0, harness_eligible=0)
    assert issue in coding._issues(r)
    r.settings["harness"] = "stock"
    assert not coding._issues(r)


def test_resolved_delta_and_format_only_loss(tmp_path):
    a = make(tmp_path, "a", 1, "screen")
    b = make(tmp_path, "b", 1, "screen")
    pending = b.attempts[1]
    pending.status, pending.error = "error", "adjudication_pending"
    job = b.attempts[2]
    job.status, job.error = "fail", "requirements"
    job.checks.update(answer_format=False, verdict=False, no_false_positives=True)
    text, _ = coding.comparison([a], [b])
    assert "Net change on resolved pairs -1" in text
    assert "Candidate · 2/4 strict" in text
    assert "answer_format × 1" in text and "verdict ×" not in text
    detail = history.report(b)
    assert "Unobserved after parse failure" in detail
    assert "campaign seconds per verified success" not in detail
    assert "verdict" not in history.observed_checks(job)
    assert "no_false_positives" not in history.observed_checks(job)


def test_treatment_negative_controls_are_not_exposure(tmp_path):
    a, b = [make(tmp_path, arm, 1, "sessions") for arm in "ab"]
    b.settings.update(harness="schema", harness_digest=digest("schema"))
    for job in b.attempts:
        job.metrics.update(harness_eligible=0, harness_offered=0, harness_validated=0)
    assert not coding._issues(b)
    text, problems = coding.comparison([a], [b])
    assert problems and "Cannot attribute a difference to the harness" in text
