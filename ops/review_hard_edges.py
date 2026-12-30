"""Read-only, supplemental coverage for saved v1 grades in an isolated Lima job."""

import asyncio
import hashlib
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from maxbrrr import hard, history, repo_hard_go, sandbox, test_quality
from maxbrrr.domain import digest

VERSION = "hard-edge-review-v1"
FIELDS = repo_hard_go.FIELDS
BUSY = "repo-py-occupancy"


def probes(case):
    if case == BUSY:
        driver = """
import json
from maxbrrr.domain import Attempt
from maxbrrr.parallel import annotate
a,b=Attempt(case="a", flags=["foreground"]),Attempt(case="b")
annotate([a,b], {"a.1":[[10,12]],"b.1":[[9,11]]}, 10)
peers=a.metrics.get("peers_at_dispatch")
if type(peers) is float and peers.is_integer():
    peers=int(peers)
print(json.dumps([peers,a.metrics.get("useful_s")]))
"""
        return {"missing_event": (["-B", "-c", driver], b"", 0, b"[1, null]\n")}
    if case != FIELDS:
        raise ValueError("Unexpected case")
    return {
        label: ([program], b"", 0, expected.encode())
        for label, program, expected in (
            ("empty_regex", 'BEGIN{print split("a界b",a,//),a[2]}', "3 界\n"),
            ("empty_string", 'BEGIN{print split("a界b",a,""),a[2]}', "3 界\n"),
            ("empty_input", 'BEGIN{print split("",a,//),split("",a,"")}', "0 0\n"),
            ("nullable", 'BEGIN{print split("abc",a,/z*/),a[1]}', "1 abc\n"),
        )
    }


def evidence(events):
    if len(events) != 3 or not all(events):
        return {}
    base, candidate, reference = events
    missing = candidate.keys() - base.keys()
    return {
        "same_fixed_tests": candidate.keys() == reference.keys(),
        "same_all_tests": base.keys() == candidate.keys() == reference.keys(),
        "base_assertions": list(base.values()).count("assertion"),
        "base_errors": list(base.values()).count("error"),
        "missing_from_base": len(missing),
        "only_below_failed_ancestor": bool(missing)
        and candidate.keys() == reference.keys()
        and base.keys() < candidate.keys()
        and all(
            any(k.startswith(parent + "/") and v == "assertion" for parent, v in base.items())
            for k in missing
        ),
    }


def recorded(result, files, go, events):
    if events or go or result.timed_out or result.truncated or result.returncode != 1:
        return events
    lines = [s for s in result.stdout.splitlines() if s.startswith(b"MAXBRRR_TESTS=")]
    if len(lines) != 1:
        return {}
    try:
        extra = {}
        for k, state in json.loads(lines[0].removeprefix(b"MAXBRRR_TESTS=")):
            if (
                not isinstance(k, str)
                or k in extra
                or k.split("::")[0] not in files
                or state not in ("pass", "error", "assertion")
            ):
                return {}
            extra[k] = state
        return extra
    except (ValueError, TypeError, RecursionError):
        return {}


async def audit(root, rid, attempt, tmp):
    case = attempt.case
    if attempt.fixture != hard.plan(case).fixture:
        raise ValueError("Fixture mismatch")
    row = {
        "case": case,
        "trial": attempt.trial,
        "original": attempt.status,
        "evidence": "unavailable",
    }
    if attempt.status not in ("pass", "fail") or attempt.error not in (None, "requirements"):
        return dict(row, evidence="outside_grading")
    source = root / ".local/tasks" / rid / history.valid_id(attempt.key) / "changes.patch"
    if (
        not source.is_file()
        or source.resolve() != source
        or source.stat().st_nlink != 1
        or source.stat().st_size > 64 << 20
    ):
        return row
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != attempt.outcomes.get("patch_hash"):
        return dict(row, evidence="unreproduced")
    payload = tmp / "snapshot"
    payload.write_bytes(data)
    base, work = tmp / "base", tmp / "work"
    hard.stage(case, base)
    shutil.copytree(base, work)
    restored = await sandbox.run(
        work,
        ["git", "apply", "--whitespace=nowarn", "/submission"],
        extra_ro={"/submission": payload},
        timeout=15,
    )
    if restored.returncode or restored.timed_out or restored.truncated:
        return dict(row, evidence="unreproduced")
    events = []
    classify = test_quality.classify

    def track(result, files, go):
        state, values = classify(result, files, go)
        events.append(recorded(result, files, go, values))
        return state, values

    replay = hard.plan(case)
    with patch.object(test_quality, "classify", track):
        await hard.grade(replay, base, work, tmp)
    if (
        replay.status != attempt.status
        or replay.error != attempt.error
        or replay.checks != attempt.checks
        or replay.outcomes
        != {k: v for k, v in attempt.outcomes.items() if k != "initial_request_hash"}
        or any(
            replay.metrics.get(k) != attempt.metrics.get(k)
            for k in replay.metrics.keys() | attempt.metrics.keys()
            if k.startswith("tests_") and k.endswith(("_failed", "_observed"))
        )
    ):
        return dict(row, evidence="unreproduced")
    row.update(evidence="reproduced", regression=evidence(events))
    if case not in (BUSY, FIELDS):
        return row
    changes, _ = hard.collect(case, base, work)
    for name in ("reference", "candidate"):
        tree = tmp / name
        shutil.copytree(base, tree)
        if name == "candidate":
            for key, body in changes.items():
                target = tree / key
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(body)
        else:
            hard.spec(case).solve(case, tree)
        check = hard.plan(case)
        with (
            (tmp / "supplement.log").open("wb") as log,
            patch.object(hard.spec(case), "probes", probes),
        ):
            await hard.behavior(case, tree, log, check)
        if (
            any(check.checks.get(k) is None for k in probes(case))
            or any(v not in ("output_mismatch", "exit_mismatch") for v in check.outcomes.values())
            or (name == "reference" and not all(check.checks.values()))
        ):
            return dict(row, evidence="unavailable")
        row[name] = {k: check.checks[k] for k in probes(case)}
    return row


async def review(root, rid):
    run = history.read(root, history.valid_id(rid))
    if (
        hard.VERSION != "repository-hard-v1"
        or run.settings.get("grader") != hard.VERSION
        or run.interrupted
        or not run.ended
        or run.conflicts
    ):
        raise ValueError("Expected complete v1 run")
    rows = []
    for a in run.attempts:
        if a.case in (FIELDS, BUSY) or (
            a.case != repo_hard_go.SUB and a.metrics.get("test_quality") == 0
        ):
            with TemporaryDirectory() as name:
                row = await audit(root, rid, a, Path(name))
            if row.get("candidate") and not all(row["candidate"].values()):
                with TemporaryDirectory() as name:
                    if row != await audit(root, rid, a, Path(name)):
                        row = {
                            "case": a.case,
                            "trial": a.trial,
                            "original": a.status,
                            "evidence": "unstable",
                        }
            rows.append(row)
    return {
        "version": VERSION,
        "run": rid,
        "run_digest": digest(run.model_dump()),
        "reviewer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(review(Path.cwd(), sys.argv[1])), sort_keys=True))
