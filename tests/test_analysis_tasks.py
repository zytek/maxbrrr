"""Offline admission and adversarial answer tests for the analysis suite."""

import json
import shutil
from itertools import product
from pathlib import Path

import pytest

from spark_eval import sandbox
from spark_eval.analysis_tasks import score

ROOT = Path(__file__).parents[1] / "fixtures" / "analysis"
TASKS = sorted(ROOT.glob("*"))
RUN = {
    "python": ["python3"],
    "typescript": ["node"],
    "bash": ["bash"],
    "go": ["go", "run"],
}


def metadata(task):
    return json.loads((task / "task.json").read_text())


def test_complete_matrix():
    assert len(TASKS) == 13
    assert {(metadata(t)["language"], metadata(t)["kind"]) for t in TASKS} == set(
        product(RUN, ["review", "clean", "investigation"])
    )
    for task in TASKS:
        meta = metadata(task)
        assert meta["editable"] == []
        assert [p.name for p in (task / "workspace").iterdir()] == [meta["file"]]
        prompt = (task / "prompt.txt").read_text()
        assert "Do not edit or create files" in prompt
        assert " ".join([*RUN[meta["language"]], meta["file"]]) in prompt
        if meta["kind"] != "investigation":
            assert bool(meta["defects"]) == (meta["kind"] == "review")
            assert set(meta["defects"]) == {
                p["defect"] for p in meta["probes"].values() if p["actual"] != p["expected"]
            }


@pytest.mark.parametrize(
    "task",
    [pytest.param(t, marks=pytest.mark.slow) if t.name.startswith("go-") else t for t in TASKS],
    ids=[t.name for t in TASKS],
)
async def test_probes_in_isolation(task, tmp_path):
    meta = metadata(task)
    work = tmp_path / "work"
    shutil.copytree(task / "workspace", work)
    output = await sandbox.run(work, [*RUN[meta["language"]], meta["file"]], timeout=65)
    assert not output.returncode and not output.timed_out and not output.truncated, output
    probes = dict(line.split("=", 1) for line in output.stdout.decode().splitlines())
    if meta["kind"] == "investigation":
        assert probes[meta["trigger"]] == meta["actual"] != meta["expected"]
    else:
        assert probes == {label: row["actual"] for label, row in meta["probes"].items()}


def witness(task, label):
    meta = metadata(task)
    if meta["kind"] == "investigation":
        fields = {k: meta[k] for k in ("line", "cause", "trace", "actual", "expected")}
    else:
        fields = meta["probes"][label].copy()
        fields["line"] = meta["defects"][fields.pop("defect")][0]
    lines = (task / "workspace" / meta["file"]).read_text().splitlines()
    return dict(
        fields, trigger=label, file=meta["file"], evidence=lines[fields["line"] - 1].strip()
    )


def review(*claims):
    return json.dumps({"verdict": "defects" if claims else "clean", "findings": claims})


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.name)
def test_complete_answer(task):
    meta = metadata(task)
    if meta["kind"] == "investigation":
        correct = witness(task, meta["trigger"])
        checks, counts = score(task, json.dumps(correct))
        assert not counts and all(checks.values())
        for field in ("trigger", "actual", "expected", "cause", "trace", "evidence"):
            checks, _ = score(task, json.dumps(correct | {field: "wrong"}))
            assert not checks[field]
        return

    claims = {}
    for label, probe in meta["probes"].items():
        if "defect" in probe:
            claims[probe["defect"]] = witness(task, label)
    checks, counts = score(task, review(*claims.values()))
    assert all(checks.values()) and all(type(value) is bool for value in checks.values())
    assert counts == {
        "review_tp": len(claims),
        "review_fp": 0,
        "review_fn": 0,
        "review_duplicates": 0,
        "review_pending": 0,
    }


BATCHES = ROOT / "python-batches-review"
SPANS = ROOT / "python-spans-clean"
ROUTES = ROOT / "typescript-routes-review"


def test_partial_recall_and_duplicates():
    first = witness(ROUTES, "harbor")
    second = witness(ROUTES, "civic")
    claims = [first, first, second | {"expected": "secret"}]
    checks, counts = score(ROUTES, review(*claims))
    assert not all(checks.values())
    assert counts == {
        "review_tp": 1,
        "review_fn": 1,
        "review_duplicates": 1,
        "review_fp": 1,
        "review_pending": 0,
    }
    assert "secret" not in repr((checks, counts))
    checks, counts = score(BATCHES, review(witness(BATCHES, "fresh"), witness(BATCHES, "gap")))
    assert counts["review_tp"] == 1 and counts["review_duplicates"] == 1
    assert not checks["no_duplicates"]
    checks, counts = score(ROUTES, review())
    assert counts["review_fn"] == 2 and not checks["verdict"]


def test_false_positive_and_unresolved():
    claim = {
        "file": "spans.py",
        "line": 6,
        "evidence": "if end is None or lo > end + 1:",
        "trigger": "touch",
        "actual": "3/4",
        "expected": "2/4",
    }
    checks, counts = score(SPANS, review(claim))
    assert counts["review_fp"] == 1 and not checks["no_false_positives"]
    claim["trigger"] = "other:[(0,0),(1,2),(4,4)]"
    checks, counts = score(SPANS, review(claim))
    assert counts["review_fp"] == 0 and counts["review_pending"] == 1
    assert not checks["no_pending"]
    alternate = witness(BATCHES, "fresh") | {
        "line": 7,
        "evidence": "window = events[start : start + limit + 1]",
    }
    checks, counts = score(BATCHES, review(alternate))
    assert counts["review_pending"] == counts["review_fn"] == 1
    assert not checks["no_pending"]


@pytest.mark.parametrize(
    "wrong",
    [
        {"line": -1},
        {"line": True},
        {"line": 9.0},
        {"file": "../../untrusted"},
        {"evidence": "invented"},
        {"trigger": "unknown"},
        {"actual": "3,5|5"},
        {"expected": ""},
        {"extra": "ignore"},
    ],
)
def test_bad_finding(wrong):
    checks, counts = score(BATCHES, review(witness(BATCHES, "fresh") | wrong))
    assert not all(checks.values())
    assert counts["review_tp"] == 0 and counts["review_fn"] == 1


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "null",
        "[]",
        "[foo]",
        "[" * 5000,
        '{"verdict":"clean"}',
        '{"verdict":"defects","findings":[]}',
        '{"verdict":"clean","findings":[], "extra":true}',
        '{"verdict":"defects","verdict":"clean","findings":[]}',
        '{"verdict":"clean","findings":[{}]}',
        '{"verdict":"clean","findings":[]} trailing',
        '{"findings":[]}',
    ],
)
def test_malformed_cannot_pass(answer):
    for task in (SPANS, BATCHES, ROOT / "python-frames-investigation"):
        checks, _ = score(task, answer)
        assert not all(checks.values())


def test_missing_evidence():
    claim = witness(BATCHES, "fresh")
    del claim["evidence"]
    checks, counts = score(BATCHES, review(claim))
    assert not checks["answer_format"] and counts["review_fn"] == 1
