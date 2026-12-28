"""Frozen standalone coding and repair diagnostics, including shared-prefix curves."""

from pathlib import Path

import httpx

from . import application, grading, history, replay, workloads
from .config import Profile
from .december import REPAIRS, TASKS
from .domain import Attempt, Run, digest

INSTRUCTION = "\nWrite only the requested Python 3 implementation. Use standard library only. No examples, explanations or tests.\n"
LONG = {"cold-window": "window", "reuse-deps": "deps", "reuse2-cache": "cache"}
RETRIEVAL = {
    "context": (
        "Implement version() returning the literal tuple of major, minor and patch release integers. No global dependencies.",
        "assert version()==(47,19,83)",
    ),
    "context-reuse": (
        "Implement label() returning the literal 'major.minor.patch' with the actual release integers. No global dependencies.",
        "assert label()=='47.19.83'",
    ),
}
VARIANTS = {
    "pages-events": (
        """Fix drain(read_batch) to collect ordered event IDs including duplicates, starting at None. Each call returns (events, continuation). Only None signals completion. Reject any repeated non-None continuation with ValueError before reading it twice. Keep going through empty batches.
def describe(events):
    return len(events)

def drain(read_batch):
    out, key = [], None
    while True:
        batch, key = read_batch(key)
        out += batch
        if key in (None, '', 0):
            break
    return out""",
        REPAIRS["pages"][1].replace("collect(", "drain(")
        + """
assert drain({None:([],''),'':([0,0],0),0:([1],None)}.__getitem__)==[0,0,1]""",
    ),
    "chunks-logs": (
        """Fix records(packets) to yield UTF-8 logs lazily. Split on LF only, stripping one CR immediately before LF. Include blank records and any nonempty tail. Input is valid UTF-8 split at arbitrary byte boundaries.
def log_id(message):
    return message[:4]

def records(packets):
    for line in b''.join(packets).decode().splitlines():
        yield line""",
        REPAIRS["chunks"][1].replace("lines(", "records(")
        + """
assert list(records([b'x\\ry\\n', b'\\n', b'z']))==['x\\ry','','z']""",
    ),
}
CURVE = ("context", "context-reuse", "window", "settings")
DEFAULT_SIZES = "1,4,8,32,64,128,192,240"
PYTHON_SUITES = (
    "single-coding",
    "single-repair",
    "single-repair-quick",
    "single-repair-standard",
    "single-repair-full",
    "single-repair-variants",
    "context-curve",
)
SUITES = (*PYTHON_SUITES, "application-single")


def cases():
    from .extra_repairs import EXTRA

    repairs = [*REPAIRS, *EXTRA]
    return dict(
        zip(
            PYTHON_SUITES,
            [
                [*TASKS, *LONG],
                repairs[:4],
                repairs[:4],
                repairs[:8],
                repairs,
                ["pages", "chunks", *VARIANTS],
                list(CURVE),
            ],
            strict=True,
        )
    )


def fixture(a: Attempt) -> tuple[str, str]:
    from .extra_repairs import EXTRA

    case = a.case.split("-at-")[0]
    case = LONG.get(case, case)
    a.family = case.split("-")[0]
    prompt, tests = (TASKS | REPAIRS | EXTRA | VARIANTS | RETRIEVAL)[case]
    if a.target and case == "settings":
        prompt = prompt.replace(
            "None in a patch dict deletes that key, even within a newly inserted dict. Lists replace as a unit and None inside a list stays.",
            "Follow the earlier deletion and list rules. Lists replace as a unit.",
        )
    return prompt, tests


def fixture_id(a: Attempt) -> str:
    return digest([INSTRUCTION, fixture(a), a.case, "curve-prefix-v2" if a.target else "prefix-v1"])


def context_targets(sizes: str | None):
    parsed = []
    for field in (sizes or DEFAULT_SIZES).split(","):
        field = field.strip()
        target = int(field[:-1]) if field.endswith("t") else int(field) * 1024
        if not 1024 <= target <= 262144 or target in parsed:
            raise ValueError("invalid context sizes")
        parsed.append(target)
    return parsed


def plan(suite: str, trials: int, limit: int, sizes: str | None = None) -> list[Attempt]:
    if suite == "application-single":
        return [
            application.plan(case).model_copy(update={"trial": i, "cap": limit, "cache": "fresh"})
            for i in range(1, trials + 1)
            for case in application.CASES
        ]
    targets = [0]
    if suite == "context-curve":
        targets = context_targets(sizes)
    out = []
    for trial in range(1, trials + 1):
        for size in targets:
            for name in cases()[suite]:
                suffix = f"{size}t" if size % 1024 else f"{size // 1024}k"
                case = f"{name}-at-{suffix}" if size else name
                group = "context" if size else "coding" if suite == "single-coding" else "repair"
                a = Attempt(case=case, trial=trial, cap=limit, target=size or None, flags=[group])
                if size or name in LONG:
                    a.cache = "fresh" if name in ("context", "cold-window") else "reuse"
                a.fixture = fixture_id(a)
                out.append(a)
    return out


def effort(p: Profile, level: str) -> str | None:
    model = p.model.lower().replace("-", "").replace(".", "")
    if p.openrouter:
        return level
    if p.engine == "generic":
        return None
    if "qwen4" in model:
        if level == "medium":
            return {"ninfer": "high", "hibana": "low"}.get(p.engine)
        return level if level in ("low", "high", "off", "xhigh") else None
    if "qwen38" in model:
        if level == "high" and p.engine in ("ninfer", "hibana"):
            return "xhigh"
        return level if level in ("off", "low", "medium", "xhigh") else None
    return None


def filler(lines: int, revision: str) -> str:
    return (
        f"Revision {revision}\nRead the reference module. For overlay, delete keys mapped to None even in newly inserted dictionaries. Preserve None in lists.\nRELEASE_MAJOR = 47\n"
        + "".join(
            ("RELEASE_MINOR = 19\n" if i == lines // 2 else "")
            + f"def transform_{i}(x): return (x + {i}) % 997\n"
            for i in range(lines)
        )
        + "RELEASE_PATCH = 83\n"
    )


def _estimated_lines(goal: int) -> int:
    # Qwen splits digits individually. Both the function name and the
    # expression grow by one token at every power of ten, starting at 10.
    remaining = goal - 64  # header, release markers and revision
    start, stop, width = 0, 10, 19
    while remaining >= (stop - start) * width:
        remaining -= (stop - start) * width
        start, stop, width = stop, stop * 10, width + 2
    return max(1, start + remaining // width)


async def calibrate(
    http: httpx.AsyncClient, p: Profile, target: int, *, key: str = "standalone"
) -> tuple[str, str]:
    revision = replay.challenge(key, 6)
    goal = target - 128
    lines = _estimated_lines(goal)
    if p.openrouter:
        return filler(lines, revision), "estimated_prefix"
    for _ in range(4):
        prefix = filler(lines, revision)
        try:
            resp = await http.post(
                p.url.removesuffix("/v1") + "/tokenize",
                json={"model": p.model, "prompt": prefix},
                timeout=90,
            )
            resp.raise_for_status()
            count = resp.json()["count"]
            if type(count) is not int or count < 1:
                raise ValueError
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            return prefix, "estimated_prefix"
        if abs(count - goal) < 32:
            return prefix, "tokenized_prefix"
        lines = min(target // 5, max(1, round(lines * goal / count)))
    return filler(lines, revision), "estimated_prefix"


async def run(root: Path, r: Run, http: httpx.AsyncClient, p: Profile, timeout: float, save):
    limit = r.settings["limit"]
    level = r.settings["mapped_effort"]
    kwargs = {"enable_thinking": level != "off"}
    if level not in ("off", "template"):
        kwargs["reasoning_effort"] = level
    if r.protocol == "application-single-v1":
        return await application.single(root, r, http, p, timeout, save, kwargs)
    prefix = ""
    calibration = ""
    prefix_ok = False
    capacities = [
        n
        for n in (p.context, r.evidence.get("context"), r.evidence.get("runtime_context"))
        if type(n) is int
    ]
    for a in [Attempt(case="warmup", cap=limit), *r.attempts]:
        warm = a.case == "warmup"
        if warm:
            r.warmup = a
        a.status = "running"
        save()
        if a.target and (not capacities or a.target + (a.cap or 0) + 256 > min(capacities)):
            a.status = "error"
            a.error = "capacity_unknown" if not capacities else "capacity_exceeded"
            a.outcomes["harness"] = "skipped"
            save()
            continue
        prompt, tests = (
            ("double(x) returns twice x.", "assert double(2)==4") if warm else fixture(a)
        )
        if a.target:
            if a.cache == "fresh":
                planned = replay.curve(a.key)
                if planned is None:
                    prefix, calibration = await calibrate(http, p, a.target, key=a.key)
                else:
                    prefix = filler(planned.lines, replay.challenge(a.key, 6))
                    calibration = planned.calibration
            a.flags.append(calibration)
        elif a.case == "cold-window":
            prefix = (
                f"Revision {replay.challenge(a.key, 6)}\nReference module follows. Do not reproduce unchanged helpers.\n"
                + "".join(f"def helper_{i}(x): return x + {i}\n" for i in range(650))
            )
        elif a.case not in LONG:
            prefix = ""
        body = {
            **p.sampling,
            "chat_template_kwargs": kwargs,
            "max_tokens": limit,
            "messages": [{"role": "user", "content": prefix + INSTRUCTION + prompt}],
        }
        if not warm:
            history.atomic(
                grading.answer_path(root, r, a).with_suffix(".prompt"),
                (prefix if len(prefix) <= 16384 else "[Long context prefix omitted]\n")
                + INSTRUCTION
                + prompt,
                create=True,
            )
        result = await workloads.request(http, p, a, body, timeout)
        if result.calls:
            a.flags.append("unexpected_tool")
        workloads.cache_flags(a)
        if a.cache == "reuse" and not prefix_ok:
            a.flags.append("failed_prefix")
        if a.metrics.get("output_tokens") is None:
            a.flags.append("missing_usage")
        elif (a.metrics.get("output_tokens") or 0) > (a.cap or 0):
            a.flags.append("over_cap")
            if "limit" not in r.conflicts:
                r.conflicts.append("limit")
        a.answer_hash = grading.sha(result.text)
        history.atomic(grading.answer_path(root, r, a), result.text, create=True)
        if level == "off" and (result.reasoning or a.metrics.get("reasoning_tokens")):
            a.flags.append("reasoning_mismatch")
            if "reasoning" not in r.conflicts:
                r.conflicts.append("reasoning")
        if a.target:
            count = a.metrics.get("input_tokens")
            if not count or abs(count - a.target) > max(256, a.target * 0.03):
                a.flags.append("size_unverified" if not count else "off_target")
        await grading.grade(a, result.text, tests, transport=result.error or "ok")
        if a.cache == "fresh":
            prefix_ok = a.status == "pass"
        save()
