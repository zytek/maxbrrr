import hashlib
import json
from pathlib import Path

from spark_eval import assessment, history, tasks
from spark_eval.analysis_tasks import score
from spark_eval.domain import Attempt, Run

ROOT = Path(__file__).parents[1]


def example(a):
    return Run(
        id="sample",
        profile="p",
        model="m",
        protocol="task-v1",
        engine="generic",
        evaluator="test",
        settings={},
        attempts=[a],
    )


def test_explain_partial_failures():
    a = Attempt(
        case="go-cancellation-fix",
        status="fail",
        checks={"edit_scope": True, "existing_tests": True, "regression_test": False},
    )
    run = example(a)
    before = run.model_dump()
    rows = assessment.project(run)
    assert rows[0].status == "fail"
    assert rows[0].requirements[-1].result == "pass"
    assert run.model_dump() == before
    for fmt in ("markdown", "html", "csv", "json"):
        assert "functional" in assessment.render({"example": rows}, fmt)
    a.checks = {"edit_scope": False}
    assert assessment.project(example(a))[0].requirements[-1].result == "blocked"
    a.checks = {}
    assert assessment.project(example(a))[0].requirements[-2].result == "unknown"


def test_invalid_format_and_pending_are_not_wrong_diagnoses():
    a = Attempt(
        case="sample-review",
        status="fail",
        checks={"answer_format": False, "verdict": False, "no_duplicates": True},
    )
    assert [r.result for r in assessment.project(example(a))[0].requirements] == [
        "fail",
        "unknown",
        "unknown",
    ]
    a.checks = {"answer_format": True, "no_pending": False}
    assert assessment.project(example(a))[0].requirements[-1].result == "unknown"


def test_quote_replay_is_hash_checked_and_never_rescores_original(tmp_path):
    task = ROOT / "fixtures/analysis/go-snapshots-review"
    meta = json.loads((task / "task.json").read_text())
    lines = (task / "workspace" / meta["file"]).read_text().splitlines()
    n = meta["defects"]["alias"][0]
    probe = meta["probes"]["loop"]
    finding = {
        "file": meta["file"],
        "line": n - 1,
        "evidence": lines[n - 1].strip(),
        "trigger": "loop",
        "expected": probe["expected"],
        "actual": probe["actual"],
    }
    raw = json.dumps({"verdict": "defects", "findings": [finding]}).encode()
    checks, metrics = score(task, raw.decode())
    a = tasks.plan(task)
    a.checks = {"edit_scope": True, **checks}
    a.metrics = metrics
    a.status = "fail"
    a.error = "requirements"
    a.answer_hash = hashlib.sha256(raw).hexdigest()
    run = example(a)
    source = tmp_path / ".local/tasks" / run.id / a.key / "answer.txt"
    source.parent.mkdir(parents=True)

    def rows():
        return assessment.project(run, root=ROOT, archive=tmp_path)[0].requirements

    assert rows()[-1].reason == "answer_unavailable"
    source.write_bytes(raw)
    assert rows()[-1].reason == "recovered"
    assert any(q.name == "visible_quote_v1" and q.result == "fail" for q in rows())
    assert rows()[-2].name == "all_witnesses" and rows()[-2].result == "pass"
    assert source.read_bytes() == raw and a.status == "fail"
    source.write_bytes(raw + b" ")
    assert rows()[-1].reason == "answer_changed"
    a.fixture = "changed"
    assert rows()[-1].reason == "fixture_changed"


def test_ambiguous_evidence_is_never_repaired(tmp_path):
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "mod.py").write_text("a\na\nb")
    obj = {"file": "mod.py", "line": 3, "evidence": "a"}
    assert assessment._citation(tmp_path, {"file": "mod.py"}, obj) == "ambiguous_quote"
    obj["file"] = "elsewhere"
    assert assessment._citation(tmp_path, {"file": "mod.py"}, obj) == "wrong_file"


def test_all_tracked_v1_records_readable():
    for path in (ROOT / "results").glob("*.json"):
        run = history.read(ROOT, path.stem)
        assert len(assessment.project(run)) == len(run.attempts)


def test_unwrapped_finding_preserves_failed_grade_and_validates_every_field(tmp_path):
    task = ROOT / "fixtures/analysis/bash-dispatch-review"
    meta = json.loads((task / "task.json").read_text())
    probe = meta["probes"]["night"]
    n = meta["defects"][probe["defect"]][0]
    line = (task / "workspace" / meta["file"]).read_text().splitlines()[n - 1].strip()
    finding = {
        "file": meta["file"],
        "line": n,
        "trigger": "night",
        "expected": probe["expected"],
        "actual": probe["actual"],
        "evidence": line,
    }
    raw = json.dumps(finding).encode()
    checks, metrics = score(task, raw.decode())
    a = tasks.plan(task)
    a.status, a.error = "fail", "requirements"
    a.checks = {"edit_scope": True, **checks}
    a.metrics = metrics
    a.answer_hash = hashlib.sha256(raw).hexdigest()
    r = example(a)
    f = tmp_path / ".local/tasks" / r.id / a.key / "answer.txt"
    f.parent.mkdir(parents=True)
    f.write_bytes(raw)
    before = r.model_dump()
    rows = assessment.replay(ROOT, tmp_path, r, a)
    assert rows[-1].name == "bare_finding_v1" and rows[-1].result == "pass"
    assert not rows[-1].required and not a.checks["answer_format"]
    assert before == r.model_dump()
    for change in (
        {"file": "elsewhere"},
        {"actual": "wrong"},
        {"line": n + 1},
        {"extra": True},
        {"line": str(n)},
    ):
        assert assessment._bare_finding(task, json.dumps(finding | change).encode()) != "recovered"
    assert assessment._bare_finding(task, b'{"line":1,' + raw[1:]) == "not_one_finding"
    a.checks["edit_scope"] = False
    assert len(assessment.replay(ROOT, tmp_path, r, a)) == 1
    a.checks["edit_scope"] = True
    f.write_bytes(raw + b" ")
    assert assessment.replay(ROOT, tmp_path, r, a)[0].reason == "answer_changed"


def test_trailing_review_keeps_prose_unassessed_and_strict_failure(tmp_path):
    task = ROOT / "fixtures/analysis/go-leases-clean"
    raw = 'Untrusted prefix contradicting the answer.\n  {"verdict":"clean","findings":[]}\n'
    checks, metrics = score(task, raw)
    a = tasks.plan(task)
    a.status, a.error = "fail", "requirements"
    a.checks = {"edit_scope": True, **checks}
    a.metrics = metrics
    a.answer_hash = hashlib.sha256(raw.encode()).hexdigest()
    run = example(a)
    source = tmp_path / ".local/tasks" / run.id / a.key / "answer.txt"
    source.parent.mkdir(parents=True)
    source.write_text(raw)
    before = run.model_dump()
    rows = assessment.project(run, root=ROOT, archive=tmp_path)
    diag = next(q for q in rows[0].requirements if q.name == "trailing_review_v1")
    assert diag.result == "pass" and diag.reason == "prose_unassessed" and not diag.required
    assert run.model_dump() == before and not checks["answer_format"]
    assert rows[0].status == "fail"
    for fmt in ("markdown", "html", "csv", "json"):
        assert "Untrusted prefix" not in assessment.render({"example": rows}, fmt)
    a.checks["edit_scope"] = False
    assert len(assessment.replay(ROOT, tmp_path, run, a)) == 1
    a.checks["edit_scope"] = True
    source.write_text(raw + " ")
    assert assessment.replay(ROOT, tmp_path, run, a)[0].reason == "answer_changed"


def test_trailing_review_abstains_on_ambiguity_and_runs_unchanged_checks():
    task = ROOT / "fixtures/analysis/bash-dispatch-review"
    meta = json.loads((task / "task.json").read_text())
    probe = meta["probes"]["night"]
    n = meta["defects"][probe["defect"]][0]
    line = (task / "workspace" / meta["file"]).read_text().splitlines()[n - 1].strip()
    finding = {
        "file": meta["file"],
        "line": n,
        "trigger": "night",
        "expected": probe["expected"],
        "actual": probe["actual"],
        "evidence": line,
    }

    def encode(**changes):
        return json.dumps({"verdict": "defects", "findings": [finding | changes]})

    prefix = "A review follows.\n"
    obj = encode()
    assert assessment._trailing_review(task, prefix + obj).result == "pass"
    assert assessment._trailing_review(task, prefix + encode(line=1)).result == "fail"
    assert assessment._trailing_review(task, prefix + encode(trigger="other:x")).result == "unknown"
    assert assessment._trailing_review(task, obj).result == "not_applicable"
    for text in (
        obj + "\n" + obj,
        prefix + obj + "\n" + obj,
        prefix + "{}\n" + obj,
        prefix + obj + " commentary",
        prefix + obj.replace('"line":', '"line":1, "line":'),
        prefix + obj.replace('"verdict":', '"verdict":"clean", "verdict":'),
        prefix + "```json\n" + obj,
        prefix + "[\n" + obj,
        prefix + json.dumps(finding),
        prefix + "{" * 5000 + obj,
        "Commentary " + obj,
    ):
        assert assessment._trailing_review(task, text).result == "unknown"


def test_scope_reasons_only_when_observed():
    a = Attempt(case="bash-manifest-fix", status="fail", checks={"edit_scope": False})
    assert "edit_scope · unknown" in assessment.breakdown(assessment.project(example(a)))
    a.outcomes["scope_rejection_v1"] = "nonregular+unexpected"
    rows = assessment.project(example(a))
    for fmt in ("markdown", "html", "csv", "json"):
        assert "nonregular+unexpected" in assessment.render({"example": rows}, fmt)


def test_visible_quotes_only_use_supplied_source(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "demo").write_text("   repeat  \nrepeat\n")
    (tmp_path / "other").write_text("secret")
    (workspace / "link").symlink_to(tmp_path / "other")
    claim = {"file": "demo", "line": 2, "evidence": "repeat"}
    assert assessment._visible_quotes(tmp_path, claim).result == "pass"
    assert assessment._visible_quotes(tmp_path, {"findings": []}).result == "not_applicable"
    for extra, why in [
        ({"line": 0}, "line"),
        ({"evidence": "other"}, "quote"),
        ({"file": "../other"}, "file"),
        ({"file": "link"}, "file"),
    ]:
        result = assessment._visible_quotes(tmp_path, {"findings": [claim, claim | extra]})
        assert (result.result, result.reason) == ("fail", why)
