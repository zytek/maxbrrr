"""Model-free journey tests, with actual candidate execution only in Linux isolation."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from spark_eval import journey, repeats
from spark_eval.config import Profile
from spark_eval.domain import Attempt, Run
from spark_eval.pi import PiResult

ROOT = Path(__file__).resolve().parents[1]
P = Profile(model="demo", url="http://localhost/v1", context=32768)


def example(root):
    shutil.copytree(ROOT / "fixtures/journey", root / "fixtures/journey")
    return Run(
        profile="demo",
        engine="generic",
        model="demo",
        evaluator="test",
        protocol="journey-v1",
        settings={},
        attempts=journey.plan(root),
    )


async def test_cumulative_no_hidden_feedback(tmp_path, monkeypatch):
    r = example(tmp_path)
    prompts = []
    tag = ""

    async def simulate(work, prompt, **options):
        nonlocal tag
        assert options["persist"]
        assert "grader" not in prompt and "secret" not in str(list(work.rglob("*")))
        if prompts:
            assert tag not in prompt
            assert (work / "jobs.py").read_text() == str(len(prompts))
        else:
            tag = re.search("[0-9a-f]{16}", prompt)[0]
            (work / ".sessions").mkdir()
            (work / ".sessions/test.jsonl").write_text("{}")
        prompts.append(prompt)
        (work / "jobs.py").write_text(str(len(prompts)))
        text = json.dumps(
            {"release": tag, "bug": False, "reason": "retry-is-noop", "observed": ["z", "a", "b"]}
        )
        return PiResult(None, {"elapsed_s": 1.5, "output_tokens": 15}, text, b"trace")

    async def grade(src, a, private, i, code):
        (private / "secret").write_text("private")
        assert code == str(i)
        a.checks["submit"] = i % 2 == 0
        a.status = "pass" if all(a.checks.values()) else "fail"

    monkeypatch.setattr(journey, "run_pi", simulate)
    monkeypatch.setattr(journey, "_grade", grade)
    await journey.run(tmp_path, r, P, 20, lambda: None)
    assert [a.status for a in r.attempts] == ["fail", "pass", "fail", "pass"]
    assert [a.outcomes["progress_submit"] for a in r.attempts] == [
        "missing",
        "recovered",
        "regressed",
        "recovered",
    ]
    assert tag and tag not in r.model_dump_json()
    assert len(prompts) == 4 and r.attempts[-1].checks["instruction"]
    assert "All stages passed 0/1 · Final code passed 1/1" in repeats.render([[r]])
    assert not journey._handoff('{"release":"no","release":"yes"}', "yes")["instruction"]
    assert not journey._handoff('{"release":"no"}', "yes")["instruction"]
    assert not journey._handoff('{"bug":0,"reason":"retry-is-noop"}', "yes")["diagnosis"]


@pytest.mark.parametrize("outcome", ["pi_timeout", "invalid_snapshot", "history_missing"])
async def test_grade_safe_snapshot_on_interruption(tmp_path, monkeypatch, outcome):
    r = example(tmp_path)

    async def simulate(work, prompt, **options):
        if outcome != "history_missing":
            (work / ".sessions").mkdir()
            (work / ".sessions/test.jsonl").write_text("{}")
        if outcome == "invalid_snapshot":
            (work / "jobs.py").unlink()
            (work / "jobs.py").symlink_to(tmp_path / "outside")
        return PiResult(outcome if outcome == "pi_timeout" else None, {}, "", b"")

    async def grade(src, a, private, i, code):
        assert outcome != "invalid_snapshot"
        a.status = "pass"

    monkeypatch.setattr(journey, "run_pi", simulate)
    monkeypatch.setattr(journey, "_grade", grade)
    await journey.run(tmp_path, r, P, 20, lambda: None)
    first, *blocked = r.attempts
    assert first.error == outcome and first.status != "pass"
    assert first.outcomes["snapshot"] == ("fail" if outcome == "invalid_snapshot" else "pass")
    assert all(a.error == "missing_prerequisite" for a in blocked)


REFERENCE = r"""
import json, sys, re
names = []
keys = {}
def valid(v):
    return type(v) is str and re.fullmatch('[a-z][a-z0-9-]{0,15}', v)

def act(x):
    if type(x) is not dict:
        return 'invalid'
    if set(x) == {'submit'} and valid(x['submit']):
        names.append(x['submit'])
        return 'ok'
    if set(x) == {'key','batch'}:
        k, b = x['key'], x['batch']
        if valid(k) and type(b) is list and b and all(map(valid, b)):
            if k in keys:
                return 'ok' if keys[k] == b else 'invalid'
            names.extend(b)
            keys[k] = b
            return 'ok'
    if x.get('list') is True and set(x) <= {'list','at'}:
        n = x.get('at',len(names))
        if type(n) is int and 0 <= n <= len(names):
            return names[:n]
    return 'invalid'

if '--stream' in sys.argv:
    for line in sys.stdin:
        print(json.dumps(act(json.loads(line))), flush=True)
else:
    print(json.dumps(list(map(act, json.load(sys.stdin)))))
"""


@pytest.mark.skipif(sys.platform != "linux", reason="requires the isolated Linux grader")
async def test_queue_verifier_in_sandbox(tmp_path):
    src = ROOT / "fixtures/journey/queue"
    for code, expected in [(REFERENCE, "pass"), ((src / "workspace/jobs.py").read_text(), "fail")]:
        a = Attempt(case="queue-handoff")
        await journey._grade(src, a, tmp_path, 4, code)
        assert a.status == expected, (a, (tmp_path / "grader.log").read_bytes())
        assert a.checks["compatibility"]
        assert a.checks["streaming"] == (expected == "pass")
