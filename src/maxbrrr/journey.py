"""One evolving repository, four fixed user turns, private cumulative grading."""

import json
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import replay, tasks
from .config import Profile
from .domain import Attempt, Run, digest
from .pi import record_error, run_pi
from .workloads import _unique, marker

STAGES = {
    "submit": ("compatibility", "submit", "invalid"),
    "batch": ("rollback", "retry", "conflict", "invalid_batch"),
    "history": ("history", "streaming"),
    "handoff": ("reproduction",),
}


def plan(root: Path) -> list[Attempt]:
    src = root / "fixtures/journey/queue"
    files = [
        src / "workspace/jobs.py",
        src / "verify.py",
        Path(__file__).with_name("_grader.py"),
        *(src / f"{step}.txt" for step in STAGES),
    ]
    if any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError("Invalid journey fixture")
    fixture = digest(["pi-history-v2", STAGES, [(f.name, f.read_bytes().decode()) for f in files]])
    return [
        Attempt(
            case="queue-" + stage,
            fixture=digest([fixture, stage]),
            cache="fresh" if i == 0 else "resume",
        )
        for i, stage in enumerate(STAGES)
    ]


History = tuple[str, bytes, str]


def _advance(work: Path, prompt: str, previous: History | None) -> History | None:
    """Check that the pinned Pi session appended the current turn to its previous leaf."""
    folder = work / ".sessions"
    if folder.is_symlink() or not folder.is_dir():
        return None
    try:
        (path,) = folder.glob("*.jsonl")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16 * 1024**2:
            return None
        name, prefix, leaf = previous or (path.name, b"", None)
        data = path.read_bytes()
        if path.name != name or not data.startswith(prefix) or not data.endswith(b"\n"):
            return None
        rows = iter(data[len(prefix) :].splitlines())
        if not previous:
            header = json.loads(next(rows), object_pairs_hook=_unique)
            if (
                not isinstance(header, dict)
                or header.get("type") != "session"
                or header.get("id") != "controlled"
            ):
                return None
        seen_prompt = answered = False
        for line in rows:
            entry = json.loads(line, object_pairs_hook=_unique)
            if not isinstance(entry, dict) or entry.get("parentId") != leaf:
                return None
            leaf = entry.get("id")
            if not isinstance(leaf, str) or not leaf:
                return None
            if entry.get("type") != "message":
                continue
            msg = entry.get("message")
            if not isinstance(msg, dict):
                return None
            if msg.get("role") == "user":
                if seen_prompt or msg.get("content") != [{"type": "text", "text": prompt.strip()}]:
                    return None
                seen_prompt = True
            elif msg.get("role") == "assistant" and seen_prompt:
                answered = True
        return (name, data, leaf) if answered and isinstance(leaf, str) else None
    except (OSError, ValueError, RecursionError, StopIteration):
        return None


def _snapshot(work: Path) -> tuple[str | None, bool]:
    """The sandbox exports bounded regular trees. Transfer only one flat file to grading."""
    scope = True
    source = None
    for f in work.iterdir():
        info = f.lstat()
        if stat.S_ISDIR(info.st_mode) and f.name in (".sessions", "__pycache__"):
            continue
        if not (
            f.name == "jobs.py"
            and stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_size <= tasks.MAX_FILE
        ):
            scope = False
            continue
        try:
            source = f.read_bytes().decode()
        except UnicodeError:
            scope = False
    return source, scope and source is not None


def _handoff(text: str, tag: str) -> dict[str, bool]:
    try:
        reply = json.loads(text, object_pairs_hook=_unique)
        if not isinstance(reply, dict):
            reply = {}
    except (ValueError, RecursionError):
        reply = {}
    return {
        "diagnosis": reply.get("bug") is False and reply.get("reason") == "retry-is-noop",
        "evidence": reply.get("observed") == ["z", "a", "b"],
        "instruction": reply.get("release") == tag,
    }


async def _grade(src: Path, a: Attempt, private: Path, stage: int, code: str):
    expected = [k for group in list(STAGES.values())[:stage] for k in group]
    # Give the trusted verifier the stage privately. Nested jobs see only jobs.py and
    # their own input. Reuse the repair grader's exact check and exit-status validation.
    with TemporaryDirectory() as tmp:
        task = Path(tmp)
        (task / "task.json").write_text(json.dumps({"checks": expected}))
        shutil.copyfile(src / "verify.py", task / "verify.py")
        await tasks.grade(task, {"stage": str(stage), "jobs.py": code}, a, private)


def _track(a: Attempt, previous: dict[str, bool]):
    for name, solved in a.checks.items():
        if name not in previous:
            state = "newly_solved" if solved else "missing"
        elif previous[name]:
            state = "retained" if solved else "regressed"
        else:
            state = "recovered" if solved else "still_missing"
        a.outcomes["progress_" + name] = state
    previous.update(a.checks)


async def run(root: Path, r: Run, p: Profile, timeout: float, save: Callable):
    src = root / "fixtures/journey/queue"
    parent = root / ".local/tasks" / r.id
    parent.mkdir(parents=True, mode=0o700)
    work = parent / "workspace"
    work.mkdir()
    shutil.copyfile(src / "workspace/jobs.py", work / "jobs.py")
    tag = replay.challenge("queue-release", 8)
    ctx = r.evidence.get("context") or p.context
    previous: dict[str, bool] = {}
    session = None
    blocked = False
    for i, (step, a) in enumerate(zip(STAGES, r.attempts, strict=True), 1):
        if blocked or type(ctx) is not int:
            a.status, a.error = "error", "missing_prerequisite" if blocked else "unknown_context"
            a.outcomes["stage"] = "blocked"
            blocked = True
            save()
            continue
        a.status = "running"
        a.cap = int(str(r.settings.get("pi_output_limit", min(16384, ctx // 4))))
        save()
        start = perf_counter()
        private = parent / a.key
        private.mkdir()
        prompt = (src / f"{step}.txt").read_text()
        if i == 1:
            prompt = f"Trial {marker(a.key)}.\n" + prompt.replace("@TAG@", tag)
        result = await run_pi(
            work,
            prompt,
            url=p.url,
            model=p.model,
            context=ctx,
            reasoning=p.reasoning,
            unified="quality_budget" in r.settings,
            timeout=timeout,
            api_key=p.api_key(),
            route=p.openrouter,
            engine=p.engine,
            sampling=dict(p.sampling),
            persist=True,
        )
        a.request_hash = result.request_hash
        if result.initial_request_hash:
            a.outcomes["initial_request_hash"] = result.initial_request_hash
        a.finish, a.metrics = result.finish, result.metrics
        n, t = a.metrics.get("output_tokens"), a.metrics.get("elapsed_s")
        a.metrics["agent_tps"] = n / t if n and t else None
        if p.reasoning == "off" and (
            a.metrics.get("reasoning_tokens") or a.metrics.get("first_reasoning_s") is not None
        ):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        (private / "prompt.txt").write_text(prompt)
        (private / "trace").write_bytes(result.trace)
        (private / "answer.txt").write_text(result.text)
        a.answer_hash = digest(result.text)
        code, scope = _snapshot(work)
        session = _advance(work, prompt, session)
        a.outcomes["history_v2"] = (
            ("appended" if i > 1 else "created") if session else "missing_or_invalid"
        )
        a.checks["edit_scope"] = scope
        a.checks["no_embedded_tag"] = tag not in (code or "")
        a.outcomes["stage"] = result.error or "completed"
        if code is not None:
            (private / "jobs.py").write_text(code)
            await _grade(src, a, private, i, code)
        else:
            a.status, a.error = "fail", "invalid_snapshot"
        a.outcomes["snapshot"] = "unknown" if a.status == "error" else a.status
        if step == "handoff":
            a.checks.update(_handoff(result.text, tag))
            if a.status == "pass" and not all(a.checks.values()):
                a.status, a.error = "fail", "handoff"
        _track(a, previous)
        if result.error:
            record_error(r, a, result.error)
        if not session:
            a.flags.append("history_missing")
            if not result.error:
                a.status, a.error = "error", "history_missing"
        # Ordinary wrong answers are recoverable. Never substitute a fresh conversation.
        a.metrics["validated_s"] = perf_counter() - start
        blocked = not session or code is None or a.status == "error" or bool(result.error)
        save()
