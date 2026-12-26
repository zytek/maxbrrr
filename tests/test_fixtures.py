"""Reproduce the original defect, admit a reference, then reject an incomplete fix."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from spark_eval import _grader, go_timing, verification

REPAIRS = Path(__file__).parents[1] / "fixtures" / "repairs"


@pytest.mark.parametrize(
    ("name", "file", "before", "after", "missed"),
    [
        (
            "python-redaction-fix",
            "scrub.py",
            "k.isascii() and ",
            "",
            "key_policy",
        ),
        (
            "python-pagination-fix",
            "pagination.py",
            "len(items) > limit",
            "len(items) >= limit",
            "final_page",
        ),
        (
            "typescript-config-fix",
            "config.ts",
            "flags.color ??",
            "(flags.color || undefined) ??",
            "explicit_flags",
        ),
        ("bash-manifest-fix", "manifest.sh", "read -r", "read", "literal_names"),
        pytest.param(
            "go-cancellation-fix",
            "regression_test.go",
            None,
            None,
            "regression_test",
            marks=pytest.mark.slow,
        ),
    ],
)
async def test_repair(tmp_path, name, file, before, after, missed):
    task = REPAIRS / name
    metadata = json.loads((task / "task.json").read_text())
    required = metadata["checks"]
    assert isinstance(required, list) and required and len(required) == len(set(required))
    work = tmp_path / "work"
    grader = tmp_path / "grader"
    shutil.copytree(task / "workspace", work)
    grader.mkdir()
    shutil.copyfile(_grader.__file__, grader / "grader.py")
    shutil.copyfile(task / "verify.py", grader / "verify.py")
    if name == "go-cancellation-fix":
        shutil.copyfile(work / "worker.go", grader / "original.go")
        shutil.copyfile(go_timing.__file__, grader / "go_timing.py")

    async def verify(regression=None):
        result = await verification.verify(work, grader, regression=regression)
        assert not result.timed_out and not result.truncated, result
        assert result.returncode in (0, 1) and result.stdout, result
        checks = json.loads(result.stdout)["checks"]
        assert set(checks) == set(required)
        assert all(type(value) is bool for value in checks.values())
        assert result.returncode == (0 if all(checks.values()) else 1)
        return checks

    initial = await verify()
    assert initial["existing_tests"] and not initial[missed]
    proc = await asyncio.create_subprocess_exec(
        "git", "apply", str(task / "reference.patch"), cwd=work
    )
    assert await proc.wait() == 0
    changed = {
        path.name
        for path in work.iterdir()
        if not (task / "workspace" / path.name).exists()
        or path.read_bytes() != (task / "workspace" / path.name).read_bytes()
    }
    assert changed == set(metadata["editable"])

    expected = dict.fromkeys(required, True)
    assert await verify() == expected
    path = work / file
    reference = path.read_text()
    if before is None:
        # The repaired worker alone is insufficient, even with a passing placeholder test.
        path.write_text(
            'package pipeline\nimport "testing"\nfunc TestRegression(t *testing.T) {}\n'
        )
    else:
        path.write_text(reference.replace(before, after))
    assert await verify() == {**expected, missed: False}

    if name == "python-pagination-fix":
        path.write_text("""print('{"checks":{"spoof":true}}')
raise SystemExit(0)
""")
        assert await verify() == dict.fromkeys(initial, False)

    if name == "go-cancellation-fix":
        # A late assertion still fails on the original code, but misses the deadline.
        path.write_text(reference.replace("500 * time.Millisecond", "2500 * time.Millisecond"))
        observations = {}
        assert await verify(observations) == {**expected, "regression_test": False}
        assert observations["original"] == "late"
        assert int(observations["original_ns"]) > go_timing.DEADLINE_NS

    if name == "typescript-config-fix":
        # Erasing a type export leaves all runtime examples green.
        path.write_text(
            reference.replace("export type Project", "type Project")
            + "\n/* export type Project = {}; */\n"
        )
        assert await verify() == {**expected, "exported_types": False}

        # A separate type-only export is equivalent to inline declarations.
        path.write_text(
            reference.replace("export type", "type") + "\nexport type { Options, Project };\n"
        )
        assert await verify() == expected
