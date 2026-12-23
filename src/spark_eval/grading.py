"""Versioned extraction and isolated execution for standalone Python answers."""

import hashlib
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import config, history, sandbox
from .domain import Attempt, Run, identifier, utc

VERSION = "python-v2"
# Run both compilations inside the sandbox. Never accept a candidate's ordinary
# process exit as success. As with repository tests, submissions are not trusted
# for competitive anti-cheating purposes.
_DRIVER = """
import ast, secrets, sys, types
nonce = secrets.token_hex(16)
print(nonce, flush=True)
module = sys.modules["candidate"] = types.ModuleType("candidate")
space = module.__dict__
try:
    tree = ast.parse(open("answer.py", encoding="utf8").read())
    code = compile(tree,"answer.py","exec")
except BaseException:
    print(nonce,"syntax")
    sys.exit()
allowed = (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
           ast.ClassDef, ast.Assign, ast.AnnAssign)
scope = "definitions" if all(isinstance(n,allowed) for n in tree.body) else "extra"
tests = compile(open("checks.py", encoding="utf8").read(),"checks.py","exec")
try:
    exec(code,space)
    exec(tests,space.copy())
except AssertionError:
    outcome = "assertion"
except BaseException:
    outcome = "runtime"
else:
    outcome = "pass"
print("\\n"+nonce,outcome,scope)
"""


def extract(text: str) -> tuple[str, str]:
    if not text.strip():
        return "empty", ""
    lines = text.strip("\r\n").split("\n")
    fences = [i for i, line in enumerate(lines) if line.strip().startswith("```")]
    if not fences:
        return "bare", text
    start = fences[0]
    if len(fences) > 2 or not re.fullmatch(
        r"```(?:python3?|py)?", lines[start].strip(), re.IGNORECASE
    ):
        return "ambiguous", ""
    if len(fences) == 1:
        return "unclosed", "\n".join(lines[start + 1 :])
    end = fences[1]
    if lines[end].strip() != "```":
        return "ambiguous", ""
    return ("fenced" if start == 0 and end == len(lines) - 1 else "prose"), "\n".join(
        lines[start + 1 : end]
    )


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def answer_path(root: Path, r: Run, a: Attempt) -> Path:
    return root / ".local" / "answers" / history.valid_id(r.id) / (history.valid_id(a.key) + ".txt")


async def execute(code: str, tests: str) -> tuple[str, str]:
    with TemporaryDirectory() as work:
        path = Path(work)
        (path / "answer.py").write_text(code)
        (path / "checks.py").write_text(tests)
        result = await sandbox.run(
            path, ["/usr/bin/python3", "-IS", "-c", _DRIVER], timeout=5, discard=True
        )
    if result.timed_out:
        return "timeout", "unknown"
    rows = result.stdout.splitlines()
    if not rows or not re.fullmatch(rb"[0-9a-f]{32}", rows[0]):
        return "infrastructure", "unknown"
    if result.truncated:
        return "output_limit", "unknown"
    fields = rows[-1].split()
    if result.returncode or len(fields) < 2 or fields[0] != rows[0]:
        return "aborted", "unknown"
    if fields[1] == b"syntax":
        return "syntax", "unknown"
    if (
        len(fields) != 3
        or fields[1] not in (b"pass", b"runtime", b"assertion")
        or fields[2] not in (b"definitions", b"extra")
    ):
        return "aborted", "unknown"
    return fields[1].decode(), fields[2].decode()


async def grade(a: Attempt, answer: str | None, tests: str, *, transport: str = "ok"):
    fmt, code = extract(answer or "")
    o = a.outcomes = {
        "transport": transport,
        "generation": "limit"
        if a.finish == "length"
        else "unknown"
        if answer is None
        else "empty"
        if fmt == "empty"
        else a.finish or "unknown",
        "formatting": fmt if answer is not None else "unknown",
        "extraction": "none" if not code.strip() else "direct" if fmt == "bare" else "recovered",
        "execution": "skipped",
        "scope": "unknown",
        "harness": "valid",
        "correctness": "unknown",
    }
    if answer is not None and transport == "ok":
        a.metrics["empty_answer"] = int(not answer.strip())
    if transport != "ok" or answer is None:
        if answer is None:
            o["harness"] = "missing_answer"
        a.status = "error"
        a.error = transport if transport != "ok" else "missing_answer"
        return
    if code.strip():
        try:
            o["execution"], o["scope"] = await execute(code, tests)
        except OSError:
            o["execution"] = "infrastructure"
        if o["execution"] == "infrastructure":
            o["harness"] = "infrastructure"
            a.status = "error"
            a.error = "sandbox"
            return
    passed = o["execution"] == "pass"
    o["correctness"] = "pass" if passed else "fail"
    a.checks.update(
        functional=passed,
        strict=passed and fmt == "bare" and o["scope"] == "definitions" and a.finish == "stop",
    )
    if "unexpected_tool" in a.flags or a.finish not in ("stop", "length", None):
        a.status = "fail"
        a.error = "unexpected_response"
        a.checks["strict"] = False
        return
    if "over_cap" in a.flags:
        a.status = "error"
        a.error = "over_cap"
        return
    if a.target and {"off_target", "size_unverified"}.intersection(a.flags):
        a.status = "error"
        a.error = "size_unverified"
        return
    a.status = "pass" if passed else "fail"
    a.error = None if passed else o["execution"] if code.strip() else fmt


async def regrade(root: Path, original: Run) -> Run:
    from .single import cases, fixture, fixture_id

    if not (
        original.protocol == "legacy-dec-v1"
        or original.protocol in {name + "-v1" for name in cases()}
    ):
        raise ValueError("unsupported protocol")
    r = original.model_copy(
        deep=True,
        update={
            "id": identifier(),
            "parent": original.id,
            "created": utc(),
            "ended": None,
            "evaluator": config.revision(),
            "protocol": original.protocol + "-" + VERSION,
            "warmup": None,
            "change": "regrade",
        },
    )
    r.settings["grader"] = VERSION
    r.settings["source_evaluator"] = original.evaluator
    for a in r.attempts:
        if a.status in ("pending", "running", "interrupted") or (
            a.status == "error" and a.outcomes.get("harness") != "infrastructure"
        ):
            continue
        tests = fixture(a)[1]
        if original.protocol != "legacy-dec-v1" and a.fixture != fixture_id(a):
            raise ValueError("fixture changed")
        r.evidence["checks_" + a.case] = sha(tests)
        answer = None
        path = answer_path(root, original, a)
        if path.is_file() and a.answer_hash:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == a.answer_hash:
                answer = data.decode()
        previous = a.status
        a.checks = {"original_passed": previous == "pass"}
        await grade(a, answer, tests)
        a.outcomes["previous"] = previous
        if a.status != previous:
            a.flags.append("verdict_changed" if a.status != "error" else "ungraded")
    history.finish(root, r)
    return r
