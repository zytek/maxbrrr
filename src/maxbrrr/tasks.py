"""Fresh Pi tasks with restricted file transfer into a separate grader."""

import difflib
import hashlib
import ipaddress
import json
import os
import re
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import urlsplit

from . import application, hard, repository, sandbox, verification
from .config import Profile
from .domain import WIDTH_PROTOCOLS, Attempt, Run, digest
from .history import valid_id
from .workloads import marker


def _stage_workspace(src: Path, workspace: Path, protocol: str) -> None:
    shutil.copytree(src, workspace)
    if protocol in ("width-panel-v1", "width-holdout-v1"):
        # Lima extracts fixtures afresh per run. Avoid a different ls -l prompt
        # on each repeat. These panels only contain flat, verified core tasks.
        for path in (workspace, *workspace.iterdir()):
            os.utime(path, (946684800, 946684800), follow_symlinks=False)


MAX_FILE = 512 * 1024


REPAIRS = (
    "python-pagination-fix",
    "go-cancellation-fix",
    "typescript-config-fix",
    "bash-manifest-fix",
)
ANALYSIS = (
    "python-batches-review",
    "python-spans-clean",
    "python-frames-investigation",
    "go-snapshots-review",
    "go-leases-clean",
    "go-labels-investigation",
    "typescript-routes-review",
    "typescript-quota-clean",
    "typescript-prices-investigation",
    "bash-dispatch-review",
    "bash-filter-clean",
    "bash-count-investigation",
)
CORE = REPAIRS + ANALYSIS
SUITES = {
    "application": tuple(application.CASES),
    "repository": repository.CASES,
    "repository-hard": hard.CASES,
    "expansion": (
        "go-shutdown-fix",
        "python-escaping-clean",
        "typescript-rename-fix",
        "bash-launch-review",
        "python-import-fix",
        "python-report-fix",
    ),
    "screen": (
        "go-cancellation-fix",
        "bash-dispatch-review",
        "go-leases-clean",
        "typescript-prices-investigation",
    ),
    "repairs": REPAIRS,
    "agent": ("python-batches-review", "bash-count-investigation", "typescript-config-fix"),
    "quality": ("python-pagination-fix", "bash-manifest-fix", "go-leases-clean"),
    "full": CORE,
    "confirmation": (*CORE, "real-maxbrrr-comparison-fix"),
}


def fixtures(root: Path) -> dict[str, Path]:
    available = {
        d.name: d
        for group in ("repairs", "analysis")
        for d in sorted((root / "fixtures" / group).glob("*"))
        if (d / "task.json").is_file()
    }

    for d in sorted((root / ".local" / "captures").glob("private-*")):
        if re.fullmatch("private-[a-f0-9]{64}", d.name) and not d.is_symlink() and d.is_dir():
            available[d.name] = d
    return available


def pack_id(names: list[str]) -> str:
    if (
        not isinstance(names, list)
        or not 2 <= len(names) <= 100
        or any(not isinstance(n, str) or not re.fullmatch("private-[a-f0-9]{64}", n) for n in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError("Invalid private collection")
    return "pack-" + digest(["private-pack-v1", names])


def select(root: Path, suite: str, task: str | None, trials: int | None) -> list[Attempt]:
    available = fixtures(root)
    names = (task,) if task else SUITES[suite]
    if task and re.fullmatch("pack-[a-f0-9]{64}", task):
        path = root / ".local" / "packs" / (task + ".json")
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing private collection")
        members = json.loads(path.read_text())
        if pack_id(members) != task or any(
            available.get(n) != root / ".local" / "captures" / n for n in members
        ):
            raise ValueError("Changed private collection")
        names = tuple(members)
    repeats = trials or (2 if suite == "confirmation" else 1)
    if suite == "confirmation" and repeats < 2:
        raise ValueError("confirmation needs repeated trials")
    result = []
    for i in range(repeats):
        for name in names:
            if name in application.CASES:
                a = application.plan(name)
            elif name in hard.CASES:
                a = hard.plan(name)
            elif name in repository.CASES:
                a = repository.plan(name)
            elif name not in available:
                raise ValueError("missing fixture")
            else:
                a = plan(available[name])
            a.trial = i + 1
            result.append(a)
    return result


def fingerprint(task: Path) -> str:
    files = [task / "task.json", task / "prompt.txt", *sorted((task / "workspace").iterdir())]
    if task.parent.name == "analysis":
        files.append(Path(__file__).with_name("analysis_tasks.py"))
    else:
        files.extend([Path(__file__).with_name("_grader.py"), task / "verify.py"])
    if task.name == "go-cancellation-fix":
        files.append(Path(__file__).with_name("go_timing.py"))
    if (task / "workspace").is_symlink() or any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError("unsafe fixture")
    return digest([(f.name, f.read_bytes().decode("utf-8")) for f in files])


def plan(task: Path) -> Attempt:
    fixture = fingerprint(task)
    if task.parent.name == "captures" and task.name != "private-" + fixture:
        raise ValueError("changed private fixture")
    return Attempt(case=valid_id(task.name), fixture=fixture)


def _private_endpoint(url: str) -> bool:
    if os.getenv("MAXBRRR_PRIVATE_ENDPOINT") == url:
        return True
    try:
        return ipaddress.ip_address(urlsplit(url).hostname or "").is_loopback
    except ValueError:
        return False


def _collect_scope(
    src: Path, workspace: Path, allowed: list[str]
) -> tuple[dict[str, str], set[str]]:
    """Return only permitted flat inputs and fixed, non-identifying rejection categories."""
    before = {f.name: f.read_bytes().decode("utf-8") for f in src.iterdir()}
    editable = set(allowed)
    accepted = before.keys() | editable
    done = {}
    seen = set()
    reasons: set[str] = set()
    for f in workspace.iterdir():
        info = f.lstat()
        if f.name == "__pycache__" and stat.S_ISDIR(info.st_mode):
            continue
        if f.name in before:
            seen.add(f.name)
        if not stat.S_ISREG(info.st_mode):
            reasons.add("nonregular")
        elif info.st_nlink != 1:
            reasons.add("linked")
        elif info.st_size > MAX_FILE:
            reasons.add("oversize")
        elif f.name not in accepted:
            reasons.add("unexpected")
        else:
            try:
                done[f.name] = f.read_bytes().decode("utf-8")
            except UnicodeError:
                reasons.add("encoding")
                continue
            if f.name not in editable and before[f.name] != done[f.name]:
                reasons.add("protected")
    if before.keys() - seen:
        reasons.add("missing")
    return done, reasons


def collect(src: Path, workspace: Path, allowed: list[str]) -> tuple[dict[str, str], bool]:
    files, reasons = _collect_scope(src, workspace, allowed)
    return files, not reasons


def save_patch(base: Path, files: dict[str, str], path: Path):
    with path.open("w") as out:
        for name in sorted(files):
            old = base / name
            for line in difflib.unified_diff(
                old.read_bytes().decode("utf-8").splitlines(True) if old.exists() else [],
                files[name].splitlines(True),
                "a/" + name if old.exists() else "/dev/null",
                "b/" + name,
            ):
                out.write(line)
                if not line.endswith("\n"):
                    out.write("\n\\ No newline at end of file\n")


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
            shutil.copyfile(Path(__file__).with_name("go_timing.py"), grader / "go_timing.py")
        for name, text in files.items():
            (work / name).write_text(text)
        start = perf_counter()
        regression: dict[str, str] = {}
        if task.name == "go-cancellation-fix":
            output = await verification.verify(work, grader, regression=regression)
        else:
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
            if task.name == "go-cancellation-fix":
                # Timing observations explain the strict result without overriding the verifier.
                if checks["regression_test"]:
                    reason = "red_green"
                elif not files.get("regression_test.go"):
                    reason = "missing"
                elif regression.get("fixed") != "passed":
                    reason = "fixed_" + regression.get("fixed", "unknown")
                else:
                    reason = "original_" + regression.get("original", "unknown")
                a.outcomes["go_regression_v2"] = reason
                for side, outcome in regression.items():
                    if side.endswith("_ns"):
                        a.metrics[f"go_{side.removesuffix('_ns')}_s_v2"] = int(outcome) / 1e9
                    else:
                        a.outcomes[f"go_{side}_v2"] = outcome
        except (ValueError, TypeError, KeyError):
            a.status = "error"
            a.error = "grader_error"
            return
        a.status = "pass" if all(a.checks.values()) else "fail"
        if a.status == "fail":
            a.error = "requirements"


async def agent(
    root: Path, r: Run, p: Profile, timeout: float, save: Callable, *, only: Attempt | None = None
):
    from .pi import record_error, run_pi

    tasks = fixtures(root)
    parent = root / ".local" / "tasks" / r.id
    parent.mkdir(parents=True, mode=0o700, exist_ok=only is not None)
    for a in [only] if only else r.attempts:
        a.status = "running"
        save()
        repo = (
            application
            if a.case in application.CASES
            else hard
            if a.case in hard.CASES
            else repository
            if a.case in repository.CASES
            else None
        )
        folder = parent / a.key
        folder.mkdir(mode=0o700)
        workspace = folder / "workspace"
        task = folder if repo else tasks[a.case]
        private = task.parent.name == "captures"
        if private and (p.openrouter or not _private_endpoint(p.url)):
            a.status, a.error = "error", "private_endpoint_denied"
            continue
        src = task / "workspace"
        if repo:
            if repo.plan(a.case).fixture != a.fixture:
                raise ValueError("Repository changed")
            src = folder / "original"
            prompt = repo.stage(a.case, src)
            meta: dict = {
                "language": "javascript"
                if repo is application
                else "go"
                if a.case.startswith("repo-go-")
                else "python"
            }
        else:
            if private and plan(task).fixture != a.fixture:
                raise ValueError("private fixture changed")
            meta = json.loads((task / "task.json").read_text())
            prompt = (task / "prompt.txt").read_text()
        _stage_workspace(src, workspace, r.protocol)
        start = perf_counter()
        ctx = r.evidence.get("context") or p.context
        if type(ctx) is not int:
            a.status = "error"
            a.error = "unknown_context"
            continue
        python_tests = repo is hard and meta["language"] == "python"
        if python_tests:
            from .test_quality import dependencies

            try:
                dependencies()
            except (OSError, RuntimeError):
                a.status, a.error = "error", "missing_toolchain"
                save()
                continue
        if not await ready(meta["language"]):
            a.status = "error"
            a.error = "missing_toolchain"
            continue
        a.cap = int(str(r.settings.get("pi_output_limit", min(16384, ctx // 4))))
        budget = (
            r.settings.get("thinking_budget_tokens") if "quality_budget" not in r.settings else None
        )
        a.cache = "fresh"
        prompt = f"Trial {marker(a.key)}.\n" + prompt
        (folder / "prompt.txt").write_text(prompt)
        result = await run_pi(
            workspace,
            prompt,
            url=p.url,
            model=p.model,
            context=ctx,
            reasoning=p.reasoning,
            unified="quality_budget" in r.settings,
            review=meta.get("kind") in ("review", "clean"),
            timeout=timeout,
            api_key=p.api_key(),
            route=p.openrouter,
            engine=p.engine,
            sampling=dict(p.sampling),
            diagnostic_dir=folder if r.protocol in WIDTH_PROTOCOLS else None,
            python_tests=python_tests,
            output_limit=a.cap,
            thinking_budget=budget if type(budget) is int else None,
        )
        a.metrics.update(result.metrics)
        n, t = a.metrics.get("output_tokens"), a.metrics.get("elapsed_s")
        a.metrics["agent_tps"] = n / t if n and t else None
        if not n or not a.metrics.get("input_tokens"):
            a.flags.append("missing_usage")
        if a.metrics.get("cached_tokens") is None:
            a.flags.append("cache_unknown")
        a.request_hash = getattr(result, "request_hash", None)
        if initial := getattr(result, "initial_request_hash", None):
            a.outcomes["initial_request_hash"] = initial
        a.finish = getattr(result, "finish", None)
        if p.reasoning == "off" and (
            a.metrics.get("reasoning_tokens") or a.metrics.get("first_reasoning_s") is not None
        ):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        (folder / "trace.bin").write_bytes(result.trace)
        answer = result.text.encode()
        (folder / "answer.txt").write_bytes(answer)
        a.answer_hash = hashlib.sha256(answer).hexdigest()
        if result.error:
            record_error(r, a, result.error)
        elif repo:
            await repo.grade(a, src, workspace, folder)
        else:
            files, rejected = _collect_scope(src, workspace, meta["editable"])
            ok = not rejected
            if rejected:
                a.outcomes["scope_rejection_v1"] = "+".join(sorted(rejected))
            a.checks["edit_scope"] = ok
            patch = folder / "changes.patch"
            save_patch(src, files, patch)
            a.outcomes["patch_hash"] = hashlib.sha256(patch.read_bytes()).hexdigest()
            if task.parent.name == "analysis":
                from .analysis_tasks import score

                checks, metrics = score(task, result.text)
                a.checks.update(checks)
                a.metrics.update(metrics)
                if metrics.get("review_pending"):
                    a.error = "adjudication_pending"
                    a.status = "error"
                elif not ok or not checks or not all(a.checks.values()):
                    a.error = "requirements"
                    a.status = "fail"
                else:
                    a.status = "pass"
            elif ok:
                await grade(task, files, a, folder)
                if private:
                    a.checks = {
                        "edit_scope": ok,
                        **{
                            f"requirement_{i}": a.checks[k]
                            for i, k in enumerate(meta["checks"], 1)
                            if k in a.checks
                        },
                    }
            else:
                a.status = "fail"
                a.error = "edit_scope"
        a.metrics["validated_s"] = perf_counter() - start
        save()
        if a.status == "pass":
            shutil.rmtree(workspace)


async def ready(language: str) -> bool:
    tools = {
        "javascript": ["node", "--version"],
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
