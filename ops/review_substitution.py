"""Reproduce the v1 grade and audit the Go NF no-match rule inside the original Lima job."""

import asyncio
import hashlib
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch as replace_attribute

from maxbrrr import hard, history, repo_go, repo_hard_go, sandbox, test_quality
from maxbrrr.domain import digest

VERSION = "substitution-review-v2"
CASE = repo_hard_go.SUB


def correct_reference(tree: Path):
    # The built-in leaves [count, value]. Storing even an unchanged NF
    # rebuilds $0. Pop the unused value on a miss, keeping the count.
    old = "\t\t\t\tc.add(CallBuiltin, Opcode(op))\n\t\t\t\tc.assign(target)"
    new = """\t\t\t\tc.add(CallBuiltin, Opcode(op))
                name := target.(*ast.VarExpr).Name
                if scope, _ := c.scalarInfo(name); scope == resolver.Special && name == "NF" {
                    c.add(Swap)
                    c.add(Dupe)
                    missing := c.jumpForward(JumpFalse)
                    c.add(Swap)
                    c.assign(target)
                    done := c.jumpForward(Jump)
                    c.patchForward(missing)
                    c.add(Swap)
                    c.add(Drop)
                    c.patchForward(done)
                } else {
                    c.assign(target)
                }"""
    repo_go._replace(tree, "internal/compiler/compiler.go", old, new.replace("    ", "\t"))


async def probe(work, tmp, *, legacy=False):
    """Build only in the normal sandbox. Keep the executable out of test trees."""
    payload = tmp / "input"
    payload.write_bytes(b"alpha   beta\n")
    with TemporaryDirectory(dir=tmp) as top:
        tree = Path(top) / "probe"
        shutil.copytree(work, tree)
        built = await sandbox.run(
            tree, ["go", "build", "-mod=vendor", "-o", "candidate", "."], timeout=90
        )
        if built.returncode or built.timed_out or built.truncated:
            raise ValueError("Audit build unavailable")
        checks = {}
        for op in ("sub", "gsub"):
            for kind, pattern, expected in (
                ("miss", "zz", b"0 2 [alpha   beta]\n"),
                ("hit", "2", b"1 1 [alpha]\n"),
            ):
                program = "{n=" + op + "(/" + pattern + '/,"1",NF); print n,NF,"[" $0 "]"}'
                result = await sandbox.run(
                    tree,
                    ["/bin/bash", "-c", 'exec "$@" </input', "check", "./candidate", program],
                    timeout=10,
                    discard=True,
                    extra_ro={"/input": payload},
                )
                if result.timed_out or result.truncated or result.returncode:
                    raise ValueError("Audit execution unavailable")
                if legacy and kind == "miss" and result.stdout != b"0 2 [alpha beta]\n":
                    raise ValueError("Unexpected original no-match result")
                checks[op + "_" + kind] = result.stdout == expected
        return checks


def stages(attempt):
    return {
        stage: {
            "outcome": attempt.outcomes.get("tests_" + stage),
            "observed": attempt.metrics.get(f"tests_{stage}_observed"),
            "failed": attempt.metrics.get(f"tests_{stage}_failed"),
        }
        for stage in test_quality.STAGES
    }


async def observed(coro):
    # This is a standalone, single-attempt process. Record only opaque
    # comparisons of the test identities reported by the pinned v1 grader.
    identities = []
    classify = test_quality.classify

    def track(*args):
        outcome, events = classify(*args)
        identities.append(dict(events))
        return outcome, events

    with replace_attribute.object(test_quality, "classify", track):
        await coro
    return identities


async def review(root, rid, trial=1):
    run = history.read(root, history.valid_id(rid))
    (attempt,) = [a for a in run.attempts if a.case == CASE and a.trial == trial]
    if (
        hard.VERSION != "repository-hard-v1"
        or run.settings.get("grader") != hard.VERSION
        or attempt.fixture != hard.plan(CASE).fixture
    ):
        raise ValueError("Unexpected grader or fixture")
    row = {
        "version": VERSION,
        "run": rid,
        "run_digest": digest(run.model_dump()),
        "case": CASE,
        "trial": trial,
        "reviewer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "original": attempt.status,
        "reference_only": None,
        "reviewed": None,
        "evidence": "unavailable",
    }
    if run.interrupted or not run.ended or run.conflicts:
        return dict(row, evidence="incomplete")
    if attempt.status not in ("pass", "fail") or attempt.error not in (None, "requirements"):
        return dict(row, evidence="outside_grading")
    folder = root / ".local/tasks" / rid / history.valid_id(attempt.key)
    patch = folder / "changes.patch"
    if not patch.is_file():
        return row
    if patch.resolve() != patch or patch.stat().st_nlink != 1 or patch.stat().st_size > 64 << 20:
        raise ValueError("Unsafe submission")
    data = patch.read_bytes()
    if hashlib.sha256(data).hexdigest() != attempt.outcomes.get("patch_hash"):
        return dict(row, evidence="unreproduced")
    with TemporaryDirectory() as name:
        tmp = Path(name)
        patch = tmp / "submitted.patch"
        patch.write_bytes(data)
        base = tmp / "base"
        hard.stage(CASE, base)
        # Only failed runs retain a workspace. Rebuild every submission the
        # same way from its checked private diff inside the bounded guest.
        work = tmp / "restored"
        shutil.copytree(base, work)
        restored = await sandbox.run(
            work,
            ["git", "apply", "--whitespace=nowarn", "/submission"],
            timeout=15,
            extra_ro={"/submission": patch},
        )
        if restored.returncode or restored.timed_out or restored.truncated:
            return dict(row, evidence="unreproduced")
        original = hard.plan(CASE)
        events = await observed(hard.grade(original, base, work, tmp))
        if (
            original.outcomes.get("patch_hash") != attempt.outcomes.get("patch_hash")
            or not original.outcomes.get("patch_hash")
            or original.checks != attempt.checks
            or original.status != attempt.status
            or original.error != attempt.error
            or stages(original) != stages(attempt)
        ):
            return dict(row, evidence="unreproduced")
        changes, tests = hard.collect(CASE, base, work)
        candidate = tmp / "candidate"
        reference = tmp / "reference"
        shutil.copytree(base, candidate)
        shutil.copytree(base, reference)
        for key, data in changes.items():
            dest = candidate / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        repo_hard_go.solve(CASE, reference)
        old = await probe(reference, tmp, legacy=True)
        correct_reference(reference)
        fixed = await probe(reference, tmp)
        if old != {
            "sub_miss": False,
            "gsub_miss": False,
            "sub_hit": True,
            "gsub_hit": True,
        } or not all(fixed.values()):
            raise ValueError("Unexpected reference behavior")
        revised = hard.plan(CASE)
        with (tmp / "audit.log").open("wb") as log:
            await hard.behavior(CASE, reference, log, revised)
            if not all(revised.checks.values()):
                raise ValueError("Corrected reference failed v1 controls")
            (reference / "candidate").unlink()
            check = hard.plan(CASE)
            after = await observed(
                test_quality.score(check, base, candidate, reference, tests, log)
            )
        row.update(original_tests=stages(original), corrected_tests=stages(check))
        if not tests or len(events) != 3 or len(after) != 3 or not all(events + after):
            return dict(row, evidence="unavailable")
        if (
            events[:2] != after[:2]
            or events[2].keys() != after[2].keys()
            or any(stages(check)[k] != stages(original)[k] for k in ("base", "candidate"))
            or any(
                data["outcome"] not in ("pass", "assertion")
                for a in (original, check)
                for data in stages(a).values()
            )
        ):
            return dict(row, evidence="unstable")
        functional = await probe(candidate, tmp)
        # Keep the original functional and scope gates. Replace the whole
        # test-quality group, including any previously absent consistency bit.
        rest = {k: v for k, v in original.checks.items() if not k.startswith("tests_")}
        corrected = all(rest.values()) and all(check.checks.values())
        passed = corrected and all(functional.values())
        return dict(
            row,
            evidence="reproduced",
            original_checks=original.checks,
            revised_tests=check.checks,
            candidate_nf=functional,
            reference_only="pass" if corrected else "fail",
            reviewed="pass" if passed else "fail",
        )


async def confirmed(root, rid, trial=1):
    row = await review(root, rid, trial)
    if row["evidence"] == "reproduced" and (
        row["original"] != row["reference_only"] or row["original"] != row["reviewed"]
    ):
        repeat = await review(root, rid, trial)
        if repeat != row:
            return dict(row, evidence="unstable", reference_only=None, reviewed=None)
        return dict(row, replays=2)
    return dict(row, replays=1 if row["evidence"] == "reproduced" else 0)


if __name__ == "__main__":
    trial = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    print(json.dumps(asyncio.run(confirmed(Path.cwd(), sys.argv[1], trial)), sort_keys=True))
