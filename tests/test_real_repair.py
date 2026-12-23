"""Admission test for the manually pinned speed comparison repair."""

import asyncio
import json
import shutil
from pathlib import Path

from spark_eval import _grader, sandbox, verification

TASK = Path(__file__).parents[1] / "fixtures" / "repairs" / "real-spark-comparison-fix"


async def test_real_comparison_repair(tmp_path):
    meta = json.loads((TASK / "task.json").read_text())
    assert meta["kind"] == "real" and meta["language"] == "python"
    assert meta["editable"] == ["history.py"]
    work = shutil.copytree(TASK / "workspace", tmp_path / "work")
    grader = tmp_path / "grader"
    grader.mkdir()
    shutil.copyfile(_grader.__file__, grader / "grader.py")
    shutil.copyfile(TASK / "verify.py", grader / "verify.py")

    # Reproduce the actual defects independently of the additional required rows.
    reproduce = """
from history import Attempt, compare
a = Attempt("short.1", {"input_tokens": 512, "output_tokens": 512, "elapsed_s": 5, "ttft_s": 0.25})
b = Attempt("short.1", {"input_tokens": 512, "output_tokens": 1, "elapsed_s": 0.1})
c = Attempt("short.1", {"input_tokens": 512, "ttft_s": 0.3}, flags=["missing_usage"])
print(compare([(a, b), (a, c)]))
"""
    original = await sandbox.run(work, ["python3", "-c", reproduce], timeout=10, discard=True)
    assert original.returncode == 0, original
    assert "| elapsed_s | 5 | 0.1 | -98.0% |" in original.stdout.decode()
    assert "| ttft_s | 0.25 | 0.3 | — |" in original.stdout.decode()

    async def verify(*failures):
        result = await verification.verify(work, grader)
        assert not result.timed_out and not result.truncated, result
        assert result.returncode == int(bool(failures)), result
        expected = {key: key not in failures for key in meta["checks"]}
        assert json.loads(result.stdout) == {"checks": expected}

    await verify(
        "early_stop",
        "finish_changed",
        "missing_output",
        "input_mismatch",
        "workload_flags",
        "reuse_evidence",
        "compatible_pair",
    )
    proc = await asyncio.create_subprocess_exec(
        "git", "apply", str(TASK / "reference.patch"), cwd=work
    )
    assert await proc.wait() == 0
    assert (work / "test_history.py").read_bytes() == (
        TASK / "workspace/test_history.py"
    ).read_bytes()
    await verify()

    # Wall-time masking alone can still hide valid TTFT when output usage is absent.
    path = work / "history.py"
    path.write_text(path.read_text().replace('"output_tokens_missing", ', ""))
    await verify("missing_output")
