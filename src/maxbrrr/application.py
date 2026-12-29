"""Application v2. The only execution path for a submission is sandbox.run."""

import base64
import hashlib
import json
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import app_cases, sandbox, workloads
from .domain import Attempt, digest

CASES = app_cases.CASES
BUNDLE = Path.home() / ".local/share/maxbrrr/browser-v1"
LOCK = Path(__file__).resolve().parents[2] / "ops/lima/browser.lock"
DRIVER = Path(__file__).with_name("_browser.cjs")
LIMIT = 512 * 1024
SINGLE = "\nReply with only the complete HTML document, without Markdown fences or prose."
IMAGES = ("before", "after")


def ready() -> bool:
    try:
        return (BUNDLE / "usr/lib/chromium/chromium-headless-shell").is_file() and (
            BUNDLE / ".lock"
        ).read_text().strip() == hashlib.sha256(LOCK.read_bytes()).hexdigest()
    except OSError:
        return False


def plan(case: str) -> Attempt:
    source = [f.read_text() for f in (Path(__file__), Path(app_cases.__file__), LOCK, DRIVER)]
    return Attempt(case=case, fixture=digest([app_cases.GRADER, case, *source]))


def stage(case: str, src: Path) -> str:
    src.mkdir()
    return CASES[case]


async def render(html: bytes, checks: dict[str, str]) -> sandbox.Result:
    with TemporaryDirectory() as tmp:
        work = Path(tmp) / "work"
        work.mkdir()
        (work / "index.html").write_bytes(html)
        probes = Path(tmp) / "checks"
        probes.write_text(json.dumps(checks))
        return await sandbox.run(
            work,
            ["node", "/driver.cjs"],
            timeout=20,
            discard=True,
            extra_ro={"/browser": BUNDLE, "/driver.cjs": DRIVER, "/probes.json": probes},
            env={
                "FONTCONFIG_FILE": "/browser/fonts.conf",
                "LD_LIBRARY_PATH": "/browser/usr/lib/aarch64-linux-gnu:/browser/usr/lib/aarch64-linux-gnu/pulseaudio",
            },
        )


async def preflight() -> bool:
    if not ready():
        return False
    result = await render(
        b"<!doctype html><p>ready</p>", {"ready": "document.body.innerText.trim()==='ready'"}
    )
    try:
        row = json.loads(result.stdout)
    except (ValueError, RecursionError):
        return False
    return (
        isinstance(row, dict)
        and result.returncode == 0
        and not result.truncated
        and not result.timed_out
        and (row.get("checks") == {"ready": True, "console_clean": True, "self_contained": True})
    )


async def _observe(html: bytes, probes: dict[str, str]):
    result = await render(html, probes)
    if result.timed_out:
        raise TimeoutError
    if result.truncated or result.returncode:
        raise ValueError("Browser failed")
    row = json.loads(result.stdout)
    checks = row["checks"]
    if (
        not isinstance(checks, dict)
        or set(checks) != {*probes, "self_contained", "console_clean"}
        or any(type(v) is not bool for v in checks.values())
    ):
        raise ValueError("Invalid browser checks")
    images = {name: base64.b64decode(row[name], validate=True) for name in IMAGES}
    if any(
        not (img.startswith(b"\xff\xd8") and img.endswith(b"\xff\xd9")) or len(img) > 2**20
        for img in images.values()
    ):
        raise ValueError("Invalid browser images")
    return checks, images


async def _evaluate(a: Attempt, html: bytes):
    strict = await _observe(html, app_cases.probes(a.case))
    original = strict[0]
    complete = all(a.checks.values())
    a.outcomes["strict_status"] = "pass" if complete and all(original.values()) else "fail"
    changed = app_cases.REVIEW_CHECKS.get(a.case)
    alternate = a.case in (app_cases.NETWORK, app_cases.WAREHOUSE)
    if not changed or (alternate and (not complete or all(original.values()))):
        return strict
    if any(not passed and key not in changed for key, passed in original.items()) and alternate:
        return strict
    probes = app_cases.reviewed_probes(a.case)
    revised = await _observe(html, probes)
    # Never combine steps from two different interaction sequences. A failed
    # alternate path leaves the original failure and its screenshots intact.
    if alternate and not all(revised[0].values()):
        return strict
    if any(original[key] != value for key, value in revised[0].items() if key not in changed):
        raise ValueError("Unstable browser evidence")
    if alternate:
        if (await _observe(html, probes))[0] != revised[0]:
            raise ValueError("Unstable alternate interaction")
        a.outcomes["interaction"] = "nodes-first" if a.case == app_cases.NETWORK else "empty-dash"
    for key in changed:
        if original[key] != revised[0][key]:
            a.outcomes["strict_" + key] = "pass" if original[key] else "fail"
    return revised


async def grade(a: Attempt, src: Path, workspace: Path, folder: Path):
    start = perf_counter()
    a.status, a.error = "fail", "edit_scope"
    a.checks["edit_scope"] = False
    file = workspace / "index.html"
    if workspace.is_symlink() or list(workspace.iterdir()) != [file]:
        return
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= LIMIT:
        return
    html = file.read_bytes()
    try:
        html.decode()
    except UnicodeError:
        return
    a.checks["edit_scope"] = True
    (folder / "application.txt").write_bytes(html)
    a.outcomes["source_hash"] = hashlib.sha256(html).hexdigest()
    a.status, a.error = "error", "grader_error"
    try:
        checks, images = await _evaluate(a, html)
    except TimeoutError:
        a.error = "grader_timeout"
        return
    except (ValueError, KeyError, TypeError, RecursionError):
        return
    finally:
        a.metrics["validation_s"] = perf_counter() - start
    for name, image in images.items():
        (folder / (name + ".jpg")).write_bytes(image)
        a.outcomes[name + "_hash"] = hashlib.sha256(image).hexdigest()
    a.checks.update(checks)
    (folder / "grader.log").write_text(json.dumps(checks, indent=2))
    a.status, a.error = ("pass", None) if all(a.checks.values()) else ("fail", "requirements")


async def single(root, r, http, p, timeout, save, kwargs):
    for a in r.attempts:
        folder = root / ".local/tasks" / r.id / a.key
        folder.mkdir(parents=True, mode=0o700)
        a.status = "running"
        save()
        prompt = f"Trial {workloads.marker(a.key)}.\n" + CASES[a.case] + SINGLE
        (folder / "prompt.txt").write_text(prompt)
        body = {
            **p.sampling,
            "chat_template_kwargs": kwargs,
            "max_tokens": a.cap,
            "messages": [{"role": "user", "content": prompt}],
        }
        if "thinking_budget_tokens" in r.settings:
            body["thinking_budget_tokens"] = r.settings["thinking_budget_tokens"]
        start = perf_counter()
        response = await workloads.request(http, p, a, body, timeout)
        try:
            answer = response.text.encode()
        except UnicodeError:
            a.status, a.error = "error", "malformed"
            save()
            continue
        (folder / "answer.txt").write_bytes(answer)
        a.answer_hash = hashlib.sha256(answer).hexdigest()
        workloads.cache_flags(a)
        if a.metrics.get("output_tokens") is None:
            a.flags.append("missing_usage")
        elif (a.metrics["output_tokens"] or 0) > (a.cap or 0):
            a.flags.append("over_cap")
            if "limit" not in r.conflicts:
                r.conflicts.append("limit")
        if not kwargs["enable_thinking"] and (
            response.reasoning or a.metrics.get("reasoning_tokens")
        ):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        if not response.error:
            a.checks["complete_reply"] = response.finish == "stop" and not response.calls
            a.checks["raw_html"] = answer.strip().startswith(b"<") and answer.strip().endswith(b">")
            with TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / "index.html").write_bytes(answer)
                await grade(a, folder, work, folder)
        if not response.error and "over_cap" in a.flags:
            a.status, a.error = "error", "over_cap"
        a.metrics["validated_s"] = perf_counter() - start
        save()
