"""Fresh Pi tasks with restricted file transfer into a separate grader."""

import difflib
import json
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import sandbox, verification
from .config import Profile
from .domain import Attempt, Run, digest
from .history import valid_id
from .workloads import marker

MAX_FILE = 512 * 1024


def fixtures(root: Path) -> dict[str, Path]:
    return {
        d.name: d
        for d in sorted((root / "fixtures" / "repairs").glob("*"))
        if (d / "task.json").is_file()
    }


def plan(task: Path) -> Attempt:
    files = [
        Path(__file__).with_name("_grader.py"),
        task / "task.json",
        task / "prompt.txt",
        task / "verify.py",
        *sorted((task / "workspace").iterdir()),
    ]
    return Attempt(
        case=valid_id(task.name), fixture=digest([(f.name, f.read_text()) for f in files])
    )


def collect(src: Path, workspace: Path, allowed: list[str]) -> tuple[dict[str, str], bool]:
    # Only flat fixtures in v1. Never read arbitrary paths, links or devices.
    before = {f.name: f.read_text() for f in src.iterdir()}
    done = {}
    scope = True
    for f in workspace.iterdir():
        info = f.lstat()
        if f.name == "__pycache__" and stat.S_ISDIR(info.st_mode):
            continue
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_size > MAX_FILE
            or f.name not in before.keys() | set(allowed)
        ):
            scope = False
            continue
        try:
            done[f.name] = f.read_text()
        except UnicodeError:
            scope = False
    changes = {k for k in done.keys() | before.keys() if done.get(k) != before.get(k)}
    return done, scope and changes <= set(allowed) and before.keys() <= done.keys()


def save_patch(base: Path, files: dict[str, str], path: Path):
    with path.open("w") as out:
        for name in sorted(files):
            old = base / name
            out.writelines(
                difflib.unified_diff(
                    old.read_text().splitlines(True) if old.exists() else [],
                    files[name].splitlines(True),
                    "a/" + name if old.exists() else "/dev/null",
                    "b/" + name,
                )
            )


async def grade(task: Path, files: dict[str, str], a: Attempt, private: Path):

    with TemporaryDirectory() as temp:
        base = Path(temp)
        grader = base / "grader"
        work = base / "work"
        grader.mkdir()
        work.mkdir()
        shutil.copyfile(task / "verify.py", grader / "verify.py")
        shutil.copyfile(Path(__file__).with_name("_grader.py"), grader / "grader.py")
        if task.name == "go-cancellation-fix":
            shutil.copyfile(task / "workspace" / "worker.go", grader / "original.go")
        for name, text in files.items():
            (work / name).write_text(text)
        start = perf_counter()
        output = await verification.verify(work, grader)
        a.metrics["validation_s"] = perf_counter() - start
        (private / "grader.log").write_bytes(output.stdout + b"\n" + output.stderr)
        if output.timed_out or output.truncated or output.returncode not in (0, 1):
            a.status = "error"
            a.error = "grader_timeout" if output.timed_out else "grader_error"
            return
        try:
            checks = json.loads(output.stdout)["checks"]
            if (
                not isinstance(checks, dict)
                or not checks
                or set(checks) != set(json.loads((task / "task.json").read_text())["checks"])
                or "edit_scope" in checks
                or any(type(v) is not bool for v in checks.values())
                or (output.returncode == 0) != all(checks.values())
            ):
                raise ValueError
            # The verifier's own check names must be static identifiers.
            a.checks.update({valid_id(k): v for k, v in checks.items()})
        except (ValueError, TypeError, KeyError):
            a.status = "error"
            a.error = "grader_error"
            return
        a.status = "pass" if all(a.checks.values()) else "fail"
        if a.status == "fail":
            a.error = "requirements"


async def agent(root: Path, r: Run, p: Profile, timeout: float, save: Callable):
    from .pi import run_pi

    tasks = fixtures(root)
    parent = root / ".local" / "tasks" / r.id
    parent.mkdir(parents=True, mode=0o700)
    for a in r.attempts:
        a.status = "running"
        save()
        task = tasks[a.case]
        meta = json.loads((task / "task.json").read_text())
        folder = parent / a.key
        folder.mkdir(mode=0o700)
        workspace = folder / "workspace"
        src = task / "workspace"
        shutil.copytree(src, workspace)
        start = perf_counter()
        ctx = r.evidence.get("context") or p.context
        if type(ctx) is not int:
            a.status = "error"
            a.error = "unknown_context"
            continue
        if not await ready(meta["language"]):
            a.status = "error"
            a.error = "missing_toolchain"
            continue
        a.cap = min(16384, ctx // 4)
        a.cache = "fresh"
        result = await run_pi(
            workspace,
            f"Trial {marker()}.\n" + (task / "prompt.txt").read_text(),
            url=p.url,
            model=p.model,
            context=ctx,
            reasoning=p.reasoning,
            timeout=timeout,
            api_key=os.getenv("SPARK_EVAL_API_KEY"),
            sampling=dict(p.sampling),
        )
        a.metrics.update(result.metrics)
        a.request_hash = getattr(result, "request_hash", None)
        a.finish = getattr(result, "finish", None)
        if p.reasoning == "off" and (
            a.metrics.get("reasoning_tokens") or a.metrics.get("first_reasoning_s") is not None
        ):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        (folder / "trace.bin").write_bytes(result.trace)
        (folder / "answer.txt").write_text(result.text)
        if result.error:
            a.error = result.error
            a.status = "error"
        else:
            files, ok = collect(src, workspace, meta["editable"])
            a.checks["edit_scope"] = ok
            save_patch(src, files, folder / "changes.patch")
            if ok:
                await grade(task, files, a, folder)
            else:
                a.status = "fail"
                a.error = "edit_scope"
        a.metrics["validated_s"] = perf_counter() - start
        save()
        if a.status == "pass":
            shutil.rmtree(workspace)


async def ready(language: str) -> bool:
    tools = {
        "go": ["go", "version"],
        "typescript": [
            "node",
            "--input-type=module",
            "-e",
            "import {stripTypeScriptTypes} from 'node:module'",
        ],
        "python": ["python3", "--version"],
        "bash": ["bash", "--version"],
    }
    with TemporaryDirectory() as root:
        check = await sandbox.run(Path(root), tools[language], timeout=10)
        return check.returncode == 0
