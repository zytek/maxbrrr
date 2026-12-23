"""Small synthetic record-dec.py archives. No inference and no execution of answers."""

import hashlib
import json

import pytest

from spark_eval import history
from spark_eval.legacy import import_legacy


def archive(source, *, early=False):
    reports = source / "reports/dec-2026"
    logs = source / "logs/dec"
    reports.mkdir(parents=True)
    logs.mkdir(parents=True)
    path = reports / "historical.json"
    data = {"command": "./serve-dec.sh q4 --token sk-sensitive"}
    for field, summary, names, suffix in [
        ("requests", "summary", "merge window deps cache cold-window reuse-deps reuse2-cache", ""),
        ("repair_requests", "repairs", "pages chunks settings paths", ".repairs"),
        ("context", None, "context context-reuse", ".context"),
    ]:
        rows = []
        for name in ["warmup", *names.split()]:
            row = {
                "task": name,
                "model": "/private/model",
                "passed": name != "window",
                "tokens": 80,
                "prompt": 10240,
                "seconds": 2.0,
                "decode": 53.2,
                "e2e": 40.0,
                "ttft": 0.5,
            }
            if not early:
                row.update(
                    limit=4096 if field == "context" else 8192,
                    thinking=True,
                    temperature=0.6,
                    effort="high",
                    visible=1.5,
                    reasoning_tokens=42,
                    reasoning_chunks=5,
                    finish="length" if name == "window" else "stop",
                )
            rows.append(row)
        data[field] = rows
        lines = [dict(row, answer=f"private body {row['task']} 🍏\n") for row in rows]
        if summary:
            totals = {
                "passed": sum(row["passed"] for row in rows[1:]),
                "model": "/private/model",
                "seconds": 2.0 * (len(rows) - 1),
                "median_decode": 53.2,
            }
            if summary == "summary":
                totals["ttft"] = [0.5] * 3
            data[summary] = totals
            lines.append(totals)
        (logs / f"historical{suffix}.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in lines)
        )
        if early:
            break
    path.write_text(json.dumps(data))
    return path, logs / "historical.jsonl"


def test_private_import(tmp_path):
    source, root = tmp_path / "source", tmp_path / "eval"
    report, log = archive(source)
    (log.parent / "other.jsonl").write_text("unrelated log")
    [run] = import_legacy(root, source)
    assert run.protocol == "legacy-dec-v1" and history.eligibility(run)
    assert run.profile == "historical" and run.engine == "vllm"
    assert run.settings["effort"] == "high" and run.settings["temperature"] == 0.6
    assert run.evidence["source"] == "reports/dec-2026/historical.json"
    assert run.evidence["source_sha256"] == hashlib.sha256(report.read_bytes()).hexdigest()
    assert run.evidence["coding_log_sha256"] == hashlib.sha256(log.read_bytes()).hexdigest()
    assert run.warmup is None and len(run.attempts) == 13
    assert [a.flags for a in run.attempts] == [["coding"]] * 7 + [["repair"]] * 4 + [
        ["context"]
    ] * 2
    assert [a.cap for a in run.attempts] == [8192] * 11 + [4096] * 2
    assert [a.family for a in run.attempts[4:7]] == ["window", "deps", "cache"]
    assert [a.cache for a in run.attempts[4:7]] == ["fresh", "reuse", "reuse"]
    a = run.attempts[1]
    assert a.case == "window" and a.finish == "length"
    assert a.status == "fail" and a.checks == {"legacy_passed": False}
    assert a.outcomes["correctness"] == "fail"
    assert a.metrics == {
        "input_tokens": 10240,
        "output_tokens": 80,
        "elapsed_s": 2,
        "visible_s": 1.5,
        "ttft_s": 0.5,
        "reasoning_tokens": 42,
        "reasoning_chunks": 5,
        "decode_tps": None,
        "estimated_tps": 53.2,
        "e2e_tps": 40,
    }
    private = root / ".local/answers" / run.id
    assert len(list(private.iterdir())) == 13
    answer = private / "window.1.txt"
    assert answer.read_text() == "private body window 🍏\n"
    assert hashlib.sha256(answer.read_bytes()).hexdigest() == a.answer_hash
    assert answer.stat().st_mode & 0o077 == 0
    assert not (root / "baselines").exists()
    for path in [root / "results" / f"{run.id}.json", root / "reports" / f"{run.id}.md"]:
        text = path.read_text()
        assert all(s not in text for s in ("private", "sk-sensitive", str(tmp_path), "warmup.1"))
    answer.unlink()
    assert import_legacy(root, source) == [run]
    assert answer.is_file() and len(list((root / "results").iterdir())) == 1
    answer.write_text("changed")
    with pytest.raises(ValueError, match="local answer changed"):
        import_legacy(root, source)
    assert answer.read_text() == "changed"


@pytest.mark.parametrize("problem", ["missing", "truncated", "mismatch"])
def test_early_without_matching_log(tmp_path, problem):
    source, root = tmp_path / "source", tmp_path / "eval"
    _, log = archive(source, early=True)
    if problem == "missing":
        log.unlink()
    elif problem == "truncated":
        log.write_text(log.read_text()[:100])
    else:
        log.write_text(log.read_text().replace('"tokens": 80', '"tokens": 81', 1))
    [run] = import_legacy(root, source)
    assert len(run.attempts) == 7
    assert run.settings["temperature"] is run.settings["thinking"] is None
    assert run.evidence["coding_log"] == ("missing" if problem == "missing" else "mismatch")
    assert all(a.cap is a.finish is a.answer_hash is None for a in run.attempts)
    assert all(
        a.metrics["visible_s"] is a.metrics["reasoning_tokens"] is None for a in run.attempts
    )
    assert not (root / ".local/answers").exists()


@pytest.mark.parametrize("problem", ["profile", "duplicate", "summary", "invalid"])
def test_inconsistent_report(tmp_path, problem):
    source, root = tmp_path / "source", tmp_path / "eval"
    path, _ = archive(source)
    data = json.loads(path.read_bytes())
    match problem:
        case "profile":
            data["context"][1]["effort"] = "medium"
        case "duplicate":
            data["requests"][2]["task"] = "merge"
        case "summary":
            data["summary"]["passed"] += 1
        case "invalid":
            data["requests"][2]["passed"] = "secret input"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="^invalid December report for historical$"):
        import_legacy(root, source)
    assert not root.exists()


def test_preserve_first_import(tmp_path):
    source, root = tmp_path / "source", tmp_path / "eval"
    report, log = archive(source)
    [run] = import_legacy(root, source)
    log.write_text(log.read_text().replace("private body merge", "different body"))
    with pytest.raises(ValueError, match="source answer changed"):
        import_legacy(root, source)
    assert history.read(root, run.id) == run
    report.write_text(report.read_text().replace("serve-dec.sh", "serve-sgl-dec.sh"))
    [second] = import_legacy(root, source)
    assert second.id != run.id and second.engine == "sglang"
    assert history.read(root, run.id) == run
