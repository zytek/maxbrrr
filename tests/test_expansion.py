"""Admission controls for the additional independent coding problems."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from spark_eval import _grader, verification
from spark_eval.analysis_tasks import score

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.mark.parametrize(
    ("case", "original_misses", "change", "malformed", "expected_loss"),
    [
        (
            "python-import-fix",
            {"late_error", "invalid_numbers"},
            "type(quantity) is not int",
            "not isinstance(quantity, int)",
            {"invalid_numbers"},
        ),
        (
            "python-report-fix",
            {"multiple_pages", "cross_page_order", "stable_ties"},
            "source = iter(stream)",
            "source = iter(list(stream))",
            {"multiple_pages"},
        ),
        (
            "typescript-rename-fix",
            {"new_api", "same_alias", "migrated_consumers"},
            "export { routeKey as formatId };",
            "export const formatId = (s: string) => routeKey(s);",
            {"same_alias"},
        ),
    ],
)
async def test_repairs(tmp_path, case, original_misses, change, malformed, expected_loss):
    task = FIXTURES / "repairs" / case
    meta = json.loads((task / "task.json").read_text())
    work = tmp_path / "work"
    grader = tmp_path / "grader"
    shutil.copytree(task / "workspace", work)
    grader.mkdir()
    shutil.copyfile(_grader.__file__, grader / "grader.py")
    shutil.copyfile(task / "verify.py", grader / "verify.py")

    async def verify(losses):
        result = await verification.verify(work, grader)
        assert not result.timed_out and not result.truncated, result
        assert result.returncode == int(bool(losses)), result
        checks = json.loads(result.stdout)["checks"]
        assert checks == {k: k not in losses for k in meta["checks"]}
        assert checks["existing_tests"]

    await verify(original_misses)
    proc = await asyncio.create_subprocess_exec(
        "git", "apply", str(task / "reference.patch"), cwd=work
    )
    assert await proc.wait() == 0
    await verify(set())
    source = work / meta["editable"][0]
    reference = source.read_text()
    assert reference.count(change) == 1
    source.write_text(reference.replace(change, malformed))
    await verify(expected_loss)
    if case == "python-import-fix":
        alternate = reference.replace("stock.update(pending)", "stock.update(dict(pending))")
    elif case == "typescript-rename-fix":
        alternate = reference.replace(change, "export const formatId = routeKey;")
    else:
        alternate = (
            reference.split("    while True:")[0]
            + "    yield from iter(lambda: list(islice(source, size)), [])"
            + "\n\n\ndef export"
            + reference.split("def export")[1]
        )
    assert alternate != reference
    source.write_text(alternate)
    await verify(set())


def test_launch_independent_defects_and_empty_tag():
    task = FIXTURES / "analysis" / "bash-launch-review"
    meta = json.loads((task / "task.json").read_text())
    lines = (task / "workspace" / meta["file"]).read_text().splitlines()

    def finding(key, line):
        probe = meta["probes"][key]
        return {
            "file": meta["file"],
            "line": line,
            "evidence": lines[line - 1].strip(),
            "trigger": key,
            "expected": probe["expected"],
            "actual": probe["actual"],
        }

    def check(*claims):
        return score(task, json.dumps({"verdict": "defects", "findings": claims}))

    first = finding("label", 9)
    second = finding("pair", 12)
    assert all(check(first, second)[0].values())
    assert check(first)[1]["review_fn"] == 1
    assert check(first, second, finding("mirror", 12))[1]["review_duplicates"] == 1
    spurious = finding("empty", 8) | {"expected": "run|--tag||--|night shift"}
    assert check(first, second, spurious)[1]["review_fp"] == 1
    assert not all(score(task, '{"verdict":"clean","findings":[]}')[0].values())


def test_escape_false_alarm_and_malformed_output():
    task = FIXTURES / "analysis" / "python-escaping-clean"
    assert all(score(task, '{"verdict":"clean","findings":[]}')[0].values())
    alleged = {
        "file": "fields.py",
        "line": 7,
        "evidence": "escaped = False",
        "trigger": "even",
        "expected": "x,y",
        "actual": "x\\|y",
    }
    false_report = json.dumps({"verdict": "defects", "findings": [alleged]})
    assert score(task, false_report)[1]["review_fp"] == 1
    assert not score(task, '{"verdict":"clean","findings":[],}')[0]["answer_format"]


@pytest.mark.slow
async def test_shutdown(tmp_path):
    task = FIXTURES / "repairs/go-shutdown-fix"
    work = tmp_path / "work"
    grader = tmp_path / "grader"
    shutil.copytree(task / "workspace", work)
    grader.mkdir()
    shutil.copyfile(_grader.__file__, grader / "grader.py")
    shutil.copyfile(task / "verify.py", grader / "verify.py")

    async def verify(losses):
        result = await verification.verify(work, grader)
        assert not result.timed_out and not result.truncated, result
        assert result.returncode == int(bool(losses)), result
        checks = json.loads(result.stdout)["checks"]
        assert checks == {
            k: k not in losses for k in json.loads((task / "task.json").read_text())["checks"]
        }

    await verify({"blocked_producer", "first_error", "suite_exit"})
    proc = await asyncio.create_subprocess_exec(
        "git", "apply", str(task / "reference.patch"), cwd=work
    )
    assert await proc.wait() == 0
    await verify(set())
    source = work / "consume.go"
    source.write_text(source.read_text().replace("if first == nil", "if true"))
    await verify({"first_error", "suite_exit"})
