"""Hard repository protocol. The original repository grader remains frozen for replay."""

import hashlib
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import BinaryIO

from . import repo_go, repo_hard_go, repo_hard_python, repository, sandbox, test_quality
from .domain import Attempt, digest

VERSION = "repository-hard-v2"
GRADERS = ("repository-hard-v1", VERSION)
CASES = tuple(
    case for pair in zip(repo_hard_python.CASES, repo_hard_go.CASES, strict=True) for case in pair
)
INSTRUCTIONS = """
Add regression tests in NEW files. Do not edit any existing tests or use new dependencies.
The same tests must fail by assertion on the original code and pass on both your
solution and an independent implementation. Exercise the specified behavior via
existing interfaces. No skips, build failures, panics or conditional test discovery.
All test and subtest names must run on all three versions. Keep prerequisite
failures from blocking later subtests. On the original, every failing test must
fail by assertion. Guard missing values before indexing or unpacking them."""
PYTHON = """
Use tests/test_*.py with synchronous pytest functions and plain assert.
Run python3 -m pytest -q tests/test_your_file.py. Source and offline dependencies
are already on PYTHONPATH. Only the pinned Python source and tests are included."""
GO = """
Use *_test.go files in existing packages with top-level TestName functions
(ASCII capital after Test) and t.Error or t.Fatal assertions. No TestMain. Run go test -mod=vendor ./... offline."""


def spec(case: str):
    if case in repo_hard_go.CASES:
        return repo_hard_go
    if case in repo_hard_python.CASES:
        return repo_hard_python
    raise ValueError("Invalid repository job")


def plan(case: str) -> Attempt:
    module = spec(case)
    if module is repo_hard_go:
        repo_go.verify(repository.PROJECT / "fixtures/repositories/goawk")
    else:
        repository.snapshot_files()
    paths = [
        Path(p)
        for p in (
            __file__,
            module.__file__,
            repository.__file__,
            test_quality.__file__,
            repo_go.__file__,
        )
    ]
    paths.extend([test_quality.PROBE, repository.PROJECT / "uv.lock"])
    return Attempt(
        case=case,
        fixture=digest(
            [VERSION, case, *(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths)]
        ),
    )


def stage(case: str, work: Path) -> str:
    module = spec(case)
    if module is repo_hard_go:
        shutil.copytree(repository.PROJECT / "fixtures/repositories/goawk", work)
        repo_go.verify(work)
    else:
        work.mkdir()
        for name, value in repository.snapshot_files().items():
            file = work / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(value)
    module.prepare(case, work)
    return module.CASES[case] + INSTRUCTIONS + (GO if module is repo_hard_go else PYTHON)


def collect(case: str, base: Path, work: Path) -> tuple[dict[str, bytes], dict[str, bytes]]:
    original, submitted = repository.tree(base), repository.tree(work)
    if original.keys() - submitted.keys():
        raise ValueError("Missing sources")
    module = spec(case)
    edits, tests = {}, {}
    for name, data in submitted.items():
        if original.get(name) == data:
            continue
        if (
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*", name)
            or not module.allowed(case, name)
            or b"\x00" in data
        ):
            raise ValueError("Unexpected edit")
        data.decode()
        if name.startswith("tests/") or name.endswith("_test.go"):
            if name in original or not (base / name).parent.is_dir():
                raise ValueError("Invalid test location")
            tests[name] = data
        else:
            edits[name] = data
    return edits, tests


async def behavior(case: str, work: Path, log: BinaryIO, a: Attempt):
    """Keep authored tests out of all external checks, even the protected Go build."""
    go = case in repo_hard_go.CASES
    if go:
        for key, argv in (
            ("build", ["go", "build", "-mod=vendor", "-o", "candidate", "."]),
            ("control_go_tests", ["go", "test", "-mod=vendor", "./..."]),
        ):
            start = perf_counter()
            result = await sandbox.run(work, argv, timeout=90, discard=key != "build")
            a.metrics["go_build_s" if key == "build" else "go_tests_s"] = perf_counter() - start
            log.write(result.stderr + result.stdout)
            a.checks[key] = repository.valid_result(result, key, a) and result.returncode == 0
            if not a.checks[key]:
                a.outcomes.setdefault(key, "compile_error" if key == "build" else "suite_failure")
            if key == "build" and not a.checks[key]:
                return
    for key, (argv, stdin, code, stdout) in spec(case).probes(case).items():
        with TemporaryDirectory() as tmp:
            payload = Path(tmp) / "input"
            payload.write_bytes(stdin)
            mounts = {} if go else test_quality.dependencies()
            result = await sandbox.run(
                work,
                [
                    "/bin/bash",
                    "-c",
                    'exec "$@" </input',
                    "check",
                    "./candidate" if go else "python3",
                    *argv,
                ],
                timeout=10,
                discard=True,
                extra_ro={**mounts, "/input": payload},
                env=None if go else test_quality.PY_ENV,
            )
        log.write(key.encode() + b"\n" + result.stderr[:4096] + result.stdout[:4096])
        a.checks[key] = repository.valid_result(result, key, a) and (
            result.returncode,
            result.stdout,
        ) == (code, stdout)
        if not a.checks[key] and key not in a.outcomes:
            if result.returncode != code:
                a.outcomes[key] = "exit_mismatch"
                a.metrics[key + "_actual_exit"] = result.returncode
                a.metrics[key + "_expected_exit"] = code
            else:
                a.outcomes[key] = "output_mismatch"
                a.metrics[key + "_actual_bytes"] = len(result.stdout)
                a.metrics[key + "_expected_bytes"] = len(stdout)


async def grade(a: Attempt, base: Path, work: Path, folder: Path):
    from .tasks import save_patch

    started = perf_counter()
    try:
        try:
            edits, tests = collect(a.case, base, work)
        except ValueError:
            a.checks["edit_scope"] = False
            a.status, a.error = "fail", "edit_scope"
            return
        patch = folder / "changes.patch"
        save_patch(base, {k: v.decode() for k, v in (edits | tests).items()}, patch)
        a.outcomes["patch_hash"] = hashlib.sha256(patch.read_bytes()).hexdigest()
        a.metrics["files_changed"] = len(edits) + len(tests)
        a.checks.update(edit_scope=True, implementation=bool(edits))
        with TemporaryDirectory() as tmp, (folder / "grader.log").open("wb") as log:
            clean = Path(tmp) / "clean"
            shutil.copytree(base, clean)
            for name, data in edits.items():
                target = clean / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            await behavior(a.case, clean, log, a)
            a.metrics["functional_pass"] = int(all(a.checks.values()))
            # The compiled Go binary is a grader artifact, never a test input.
            (clean / "candidate").unlink(missing_ok=True)
            reference = Path(tmp) / "reference"
            if tests:
                shutil.copytree(base, reference)
                spec(a.case).solve(a.case, reference)
            await test_quality.score(a, base, clean, reference, tests, log)
        if all(a.checks.values()):
            a.status = "pass"
        else:
            a.status, a.error = "fail", "requirements"
    except (OSError, ValueError, RuntimeError):
        a.status, a.error = "error", "grader_error"
    finally:
        a.metrics["validation_s"] = perf_counter() - started


def failure_details(a: Attempt) -> list[str]:
    """Only trusted labels and observed numeric facts, never candidate text."""
    if a.case not in CASES:
        return []
    if not a.checks:
        return ["No grading checks recorded."]
    details = []
    messages = {
        "edit_scope": "A file was removed, unsupported or outside the allowed edit scope.",
        "implementation": "No implementation edits.",
        "build": "Go build failed.",
        "control_go_tests": "Protected Go tests failed.",
        "tests_present": "No new tests submitted.",
    }
    for key, message in messages.items():
        if a.checks.get(key) is False:
            state = a.outcomes.get(key)
            if state in ("timeout", "output_limit"):
                message = f"{key} reached the time or output limit ({state})."
            details.append(message)
    reasons = {
        "assertion": "assertion failed",
        "pass": "all submitted tests passed, so no regression was demonstrated",
        "timeout": "test time limit reached",
        "output_limit": "test output limit reached",
        "invalid": "no valid test result, skipped test or runtime error",
        "compile_error": "tests did not compile",
        "collection_error": "test collection failed or was interrupted",
        "no_tests": "no tests discovered",
    }
    for stage, label in zip(
        test_quality.STAGES, ("Original", "Submitted solution", "Reference solution"), strict=True
    ):
        key = "tests_" + stage
        if a.checks.get(key) is False:
            evidence = reasons.get(a.outcomes.get(key, ""), "test evidence unavailable")
            count = a.metrics.get(key + "_observed")
            failed = a.metrics.get(key + "_failed")
            if count and failed is not None:
                evidence += f" ({failed}/{count} failed)"
            details.append(f"{label} · {evidence}.")
    if a.checks.get("tests_consistent") is False and all(
        a.outcomes.get("tests_" + s) in ("pass", "assertion") for s in test_quality.STAGES
    ):
        details.append("Different tests ran on the three trees.")
    for key, description in spec(a.case).DESCRIPTIONS[a.case].items():
        if a.checks.get(key) is not False:
            continue
        state = a.outcomes.get(key)
        info = {"timeout": "deadline exceeded", "output_limit": "output truncated"}.get(
            state or "", "failed"
        )
        if state in ("exit_mismatch", "output_mismatch"):
            unit = "exit" if state == "exit_mismatch" else "bytes"
            actual = a.metrics.get(f"{key}_actual_{unit}")
            expected = a.metrics.get(f"{key}_expected_{unit}")
            info = "unexpected exit" if unit == "exit" else "output mismatch"
            if actual is not None and expected is not None:
                info += f" ({unit} expected {expected}, observed {actual})"
        details.append(f"{key} · {description} · {info}.")
    return details
