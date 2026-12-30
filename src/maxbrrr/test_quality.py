"""Test-quality v1. The controller parses bounded results, never imports a submission."""

import json
import re
import shutil
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import BinaryIO

from . import sandbox
from .domain import Attempt

# Only these installed packages from the locked environment are visible in /deps.
# Never expose a site-packages directory, editable install, .pth or controller repo.
PACKAGES = [
    "annotated_doc",
    "annotated_types",
    "anyio",
    "certifi",
    "h11",
    "httpcore",
    "httpx",
    "idna",
    "iniconfig",
    "markdown_it",
    "mdurl",
    "packaging",
    "pluggy",
    "py.py",
    "pydantic",
    "pydantic_core",
    "pygments",
    "pytest",
    "_pytest",
    "rich",
    "shellingham",
    "typer",
    "typing_extensions.py",
    "typing_inspection",
]
PY_ENV = {
    "PYTHONPATH": "/work/src:/deps",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    "PYTEST_ADDOPTS": "-p no:cacheprovider",
}
PROBE = Path(__file__).with_name("_pytest_probe.py")
STAGES = ("base", "candidate", "reference")


def dependencies() -> dict[str, Path]:
    root = Path(sysconfig.get_path("purelib"))
    mounts = {}
    for name in PACKAGES:
        path = root / name
        if not path.exists() or path.is_symlink():
            raise RuntimeError("Locked Python test dependency unavailable")
        mounts["/deps/" + name] = path
    return mounts


def python_events(output: bytes, files: dict[str, bytes]):
    lines = [line for line in output.splitlines() if line.startswith(b"MAXBRRR_TESTS=")]
    if len(lines) != 1:
        return {}
    events = {}
    for key, state in json.loads(lines[0].removeprefix(b"MAXBRRR_TESTS=")):
        if (
            key in events
            or key.split("::")[0] not in files
            or state not in ("pass", "assertion", "error")
        ):
            return {}
        events[key] = state
    return events


def go_events(output: bytes, files: dict[str, bytes]):
    # Count only tests defined in new files. Include their subtests.
    names = set()
    for path, data in files.items():
        if re.search(rb"\bfunc\s+TestMain\s*\(", data):
            return {}
        package = "github.com/benhoyt/goawk"
        if "/" in path:
            package += "/" + path.rsplit("/", 1)[0]
        for name in re.findall(rb"(?m)^[ \t]*func[ \t]+(Test[A-Z0-9_]\w*)[ \t]*\(", data):
            names.add(package + ":" + name.decode())
    running = set()
    diagnostics = set()
    events = {}
    for line in output.splitlines():
        event = json.loads(line)
        action = event["Action"]
        if action.startswith("build-fail") or re.search(
            r"(?m)^(?:panic:|fatal error:|runtime:)", event.get("Output", "")
        ):
            return {}
        key = event.get("Package", "") + ":" + event.get("Test", "")
        parent = event.get("Package", "") + ":" + event.get("Test", "").split("/", 1)[0]
        if parent not in names:
            continue
        if key != parent and parent not in running:
            return {}
        if (
            action == "output"
            and key in running
            and re.search(r"\.go:\d+: ", event.get("Output", ""))
        ):
            diagnostics.update((key, parent))
        if action == "run":
            if key in running or key in events:
                return {}
            running.add(key)
        elif action in ("pass", "fail", "skip"):
            if key not in running or action == "skip":
                return {}
            if action == "fail":
                if key not in diagnostics:
                    return {}
                diagnostics.add(key.rsplit("/", 1)[0])
            running.remove(key)
            events[key] = "pass" if action == "pass" else "assertion"
    return events if not running and names <= events.keys() else {}


def classify(
    result: sandbox.Result, files: dict[str, bytes], go: bool
) -> tuple[str, dict[str, str]]:
    if result.timed_out:
        return "timeout", {}
    if result.truncated:
        return "output_limit", {}
    if result.returncode in (125, 126, 127):
        raise RuntimeError("Unavailable sandbox")
    if go and (
        b"[build failed]" in result.stdout
        or re.search(rb'"Action"\s*:\s*"build-fail"', result.stdout)
    ):
        return "compile_error", {}
    if not go and result.returncode == 2:
        return "collection_error", {}
    if not go and result.returncode == 5:
        return "no_tests", {}
    try:
        events = (go_events if go else python_events)(result.stdout, files)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        events = {}
    if events:
        if "error" in events.values():
            # A raised exception cannot supply the required failing assertion.
            # Preserve the other observations for diagnostic reporting only.
            return "invalid", events
        if result.returncode == 0 and all(v == "pass" for v in events.values()):
            return "pass", events
        if result.returncode == 1 and "assertion" in events.values():
            return "assertion", events
    return "invalid", {}


async def score(
    a: Attempt, base: Path, candidate: Path, reference: Path, files: dict[str, bytes], log: BinaryIO
):
    start = perf_counter()
    a.metrics["test_files"] = len(files)
    go = a.case.startswith("repo-go-")
    observed = []
    try:
        for stage, source in zip(STAGES, (base, candidate, reference), strict=True):
            key = "tests_" + stage
            if not files:
                a.outcomes[key] = "missing"
                continue
            with TemporaryDirectory() as tmp:
                work = Path(tmp) / "work"
                shutil.copytree(source, work)
                for name, data in files.items():
                    target = work / name
                    if target.exists():
                        raise RuntimeError("Test file collision")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                if go:
                    result = await sandbox.run(
                        work,
                        ["go", "test", "-json", "-count=1", "-mod=vendor", "./..."],
                        timeout=90,
                        discard=True,
                    )
                else:
                    result = await sandbox.run(
                        work,
                        ["python3", "-B", "/probe.py", *sorted(files)],
                        env=PY_ENV,
                        extra_ro={**dependencies(), "/probe.py": PROBE},
                        timeout=30,
                        discard=True,
                    )
                log.write(key.encode() + b"\n" + result.stderr[:8192] + result.stdout[-16384:])
                state, events = classify(result, files, go)
                a.outcomes[key] = state
                if events:
                    a.metrics[key + "_observed"] = len(events)
                    a.metrics[key + "_failed"] = sum(
                        value == "assertion" for value in events.values()
                    )
                    errors = list(events.values()).count("error")
                    if errors:
                        a.metrics[key + "_errors"] = errors
                observed.append(events)
        a.checks["tests_present"] = bool(files)
        if files:
            for stage in STAGES:
                key = "tests_" + stage
                a.checks[key] = a.outcomes[key] == ("assertion" if stage == "base" else "pass")
            if all(observed):
                before, after, independent = observed
                a.checks["tests_consistent"] = before.keys() == after.keys() == independent.keys()
                if go and after.keys() == independent.keys() and before.keys() < after.keys():
                    missing = after.keys() - before.keys()
                    if all(
                        any(before.get(k[:i]) == "assertion" for i, c in enumerate(k) if c == "/")
                        for k in missing
                    ):
                        a.metrics["tests_base_unreached_descendants"] = len(missing)
        a.metrics["test_quality"] = int(
            all(v for k, v in a.checks.items() if k.startswith("tests_"))
        )
    finally:
        a.metrics["test_quality_s"] = perf_counter() - start


def summary(attempts: list[Attempt], grader: str = "repository-hard-v1") -> str:
    lines = [f"## Test quality · {grader}", ""]
    for key, label in (("functional_pass", "Implementation"), ("test_quality", "Regression tests")):
        values = [a.metrics.get(key) for a in attempts]
        lines.append(
            f"{label} · {values.count(1)} passed, {values.count(0)} failed, {values.count(None)} unobserved."
        )
    lines.extend(
        [
            "",
            "| Attempt | Original | Submitted | Reference | Same tests | Test time (s) |",
            "| --- | --- | --- | --- | --- | ---: |",
        ]
    )

    def stage_result(a: Attempt, stage: str):
        key = "tests_" + stage
        state = a.outcomes.get(key, "—")
        count = a.metrics.get(key + "_observed")
        failed = a.metrics.get(key + "_failed")
        if count and failed is not None:
            if errors := a.metrics.get(key + "_errors"):
                return f"{state} ({failed} assertions failed, {errors} errors in {count} tests)"
            if absent := a.metrics.get(key + "_unreached_descendants"):
                return f"{state} ({failed}/{count} failed, {absent} absent under failed parents)"
            return f"{state} ({failed}/{count} failed)"
        return state

    for a in attempts:
        states = " | ".join(stage_result(a, s) for s in STAGES)
        same = {True: "yes", False: "no", None: "—"}[a.checks.get("tests_consistent")]
        seconds = a.metrics.get("test_quality_s")
        elapsed = f"{seconds:.2f}" if seconds is not None else "—"
        lines.append(f"| {a.key} | {states} | {same} | {elapsed} |")
    lines.append(
        "\nRequire an assertion on the original and the same tests passing on both implementations. Missing tests fail. A dash means unobserved."
    )
    return "\n".join(lines)
