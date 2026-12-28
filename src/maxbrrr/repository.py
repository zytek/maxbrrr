"""Repository v1. Only a pinned tree and task prompt enter the agent sandbox."""

import difflib
import hashlib
import io
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import sandbox
from .domain import Attempt, digest

PROJECT = Path(__file__).resolve().parents[2]
REVISION = "07673bc489cb00bf3a491d627e4cd1e4046cb9c8"
ARCHIVE = ".local/repository-v1.tar"
SOURCE = "3707874a3827c27ca48c888d8b9914c4701bc8a0c10521a74119100bee759b01"
CASES = ("repo-py-go-events", "repo-go-match", "repo-py-firmware", "repo-go-trimheader")
VERSION = "repository-v1"


def snapshot_archive() -> bytes:
    return subprocess.check_output(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(PROJECT),
            "archive",
            REVISION,
            "src/spark_eval",
            "tests",
        ],
        env={"PATH": os.environ["PATH"], "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
        timeout=15,
    )


def snapshot_files() -> dict[str, bytes]:
    cached = PROJECT / ARCHIVE
    data = cached.read_bytes() if cached.is_file() else snapshot_archive()
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for item in archive:
            if item.isfile() and item.name.endswith(".py"):
                source = archive.extractfile(item)
                if source is None or item.name in files:
                    raise ValueError("Invalid snapshot")
                files[item.name] = source.read()
    # Check every name and byte before materializing any path.
    if digest({name: hashlib.sha256(value).hexdigest() for name, value in files.items()}) != SOURCE:
        raise ValueError("Source snapshot changed")
    # This Git revision predates the rename. Verify the original manifest first,
    # then present a consistent package and command to both agents and graders.
    return {
        name.replace("src/spark_eval/", "src/maxbrrr/"): data.replace(b"spark_eval", b"maxbrrr")
        .replace(b"SPARK_EVAL", b"MAXBRRR")
        .replace(b"spark-eval recheck", b"brrr recheck")
        .replace(b'["spark-eval",', b'["brrr",')
        .replace(b"spark-eval", b"maxbrrr")
        for name, data in files.items()
    }


def spec(case: str):
    from . import repo_go, repo_python

    if case not in CASES:
        raise ValueError("Unknown repository task")
    return repo_go if case.startswith("repo-go-") else repo_python


def plan(case: str) -> Attempt:
    module = spec(case)
    if case.startswith("repo-go-"):
        module.verify(PROJECT / "fixtures/repositories/goawk")
    else:
        snapshot_files()
    fixture = digest(
        [VERSION, case, SOURCE, Path(__file__).read_text(), Path(module.__file__).read_text()]
    )
    return Attempt(case=case, fixture=fixture)


def stage(case: str, work: Path) -> str:
    if case.startswith("repo-go-"):
        shutil.copytree(PROJECT / "fixtures/repositories/goawk", work)
    else:
        work.mkdir()
        for name, value in snapshot_files().items():
            file = work / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(value)
    module = spec(case)
    module.prepare(case, work)
    return module.CASES[case]


def tree(root: Path) -> dict[str, bytes]:
    files = {}
    for file in root.rglob("*"):
        info = file.lstat()
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024**2:
            raise ValueError("Invalid transfer")
        name = file.relative_to(root)
        if "__pycache__" in name.parts and name.suffix == ".pyc":
            continue
        files[name.as_posix()] = file.read_bytes()
    return files


def collect(case: str, base: Path, work: Path, patch: Path) -> dict[str, bytes]:
    original = tree(base)
    submitted = tree(work)
    if original.keys() - submitted.keys():
        raise ValueError("Missing source")
    changes = {}
    with patch.open("w") as log:
        for name, data in sorted(submitted.items()):
            if original.get(name) == data:
                continue
            if (
                (name in original and (name.startswith("tests/") or name.endswith("_test.go")))
                or not spec(case).allowed(case, name)
                or b"\0" in data
                or any(not c.isprintable() for c in name)
            ):
                raise ValueError("Unexpected edit")
            old = original.get(name, b"").decode().splitlines(True)
            for line in difflib.unified_diff(
                old,
                data.decode().splitlines(True),
                "a/" + name if name in original else "/dev/null",
                "b/" + name,
            ):
                log.write(line)
                if not line.endswith("\n"):
                    log.write("\n\\ No newline at end of file\n")
            changes[name] = data
    return changes


def valid_result(result: sandbox.Result, key: str, attempt: Attempt | None) -> bool:
    if result.timed_out or result.truncated:
        if attempt:
            attempt.outcomes[key] = "timeout" if result.timed_out else "output_limit"
        return False
    if result.returncode in (125, 126, 127):
        raise RuntimeError("Sandbox unavailable")
    return True


async def evaluate(
    case: str, work: Path, log: Path, attempt: Attempt | None = None
) -> dict[str, bool]:
    """Compile once in isolation. Give each check its own fresh writable copy."""
    checks = {}
    go = case.startswith("repo-go-")
    executable = "./candidate" if go else "python3"
    with log.open("wb") as stream:
        if go:
            started = perf_counter()
            build = await sandbox.run(
                work, ["go", "build", "-mod=vendor", "-o", "candidate", "."], timeout=90
            )
            stream.write(build.stderr)
            if attempt:
                attempt.metrics["go_build_s"] = perf_counter() - started
            if not valid_result(build, "build", attempt):
                raise RuntimeError("Unavailable build")
            checks["build"] = build.returncode == 0
            if not checks["build"]:
                return checks
            started = perf_counter()
            tests = await sandbox.run(
                work, ["go", "test", "-mod=vendor", "./..."], timeout=90, discard=True
            )
            if attempt:
                attempt.metrics["go_tests_s"] = perf_counter() - started
            stream.write(tests.stderr + tests.stdout)
            if not valid_result(tests, "control_go_tests", attempt):
                raise RuntimeError("Unresolved Go tests")
            checks["control_go_tests"] = tests.returncode == 0
        for key, (argv, stdin, code, stdout) in spec(case).probes(case).items():
            with TemporaryDirectory() as tmp:
                payload = Path(tmp) / "input"
                payload.write_bytes(stdin)
                result = await sandbox.run(
                    work,
                    ["/bin/bash", "-c", 'exec "$@" </input', "check", executable, *argv],
                    timeout=10,
                    discard=True,
                    extra_ro={"/input": payload},
                )
            stream.write(key.encode() + b"\n" + result.stderr[:4096] + result.stdout[:4096])
            checks[key] = valid_result(result, key, attempt) and (
                result.returncode,
                result.stdout,
            ) == (code, stdout)
    return checks


async def grade(a: Attempt, base: Path, work: Path, folder: Path):
    start = perf_counter()
    patch = folder / "changes.patch"
    try:
        try:
            changes = collect(a.case, base, work, patch)
        except ValueError:
            a.checks["edit_scope"] = False
            a.status, a.error = "fail", "edit_scope"
            return
        a.outcomes["patch_hash"] = hashlib.sha256(patch.read_bytes()).hexdigest()
        a.metrics["files_changed"] = len(changes)
        a.checks["edit_scope"] = True
        with TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean"
            shutil.copytree(base, clean)
            applied = 0
            for name, data in changes.items():
                if name.startswith("tests/") or name.endswith("_test.go"):
                    continue
                target = clean / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                applied += 1
            a.checks["implementation"] = bool(applied)
            a.checks.update(await evaluate(a.case, clean, folder / "grader.log", a))
        if all(a.checks.values()):
            a.status = "pass"
        else:
            a.status, a.error = "fail", "requirements"
    except (OSError, RuntimeError):
        a.status, a.error = "error", "grader_error"
    finally:
        a.metrics["validation_s"] = perf_counter() - start
