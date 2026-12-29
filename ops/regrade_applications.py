"""Recheck application-v1 submissions inside the original Lima job. Emit a derived report."""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from maxbrrr import app_cases, application, history

VERSION = "application-review-v2"
# Keep the original action sequences, including the state carried between checks.
OLD_COUNTS = "const counts=(a,d,r)=>[text('accepted'),text('duplicates'),text('rejected')].join()=== [a,d,r].join();"
COUNTS = r"""
const counts=(a,d,r)=>['accepted','duplicates','rejected'].every((id,i)=>{
 const value=String([a,d,r][i]);
 const label=get(id).innerText.trim().toLowerCase().replace(/\s+/g,' ');
 return visible(id) && (label===value ||
   new RegExp('^'+id+' *:? *'+value+'$').test(label) ||
   new RegExp('^'+value+' *'+id+'$').test(label));
});
"""
OLD_LAYER = "painted(id,attr(id,'cx'),290)"
# Sample the interior on either side of the wheel's vertical axis. Even a wheel
# with the smallest allowed radius overlaps the body at all these positions.
LAYER = """[-1,1].every(side=>[288,292,296].some(y=>
 [5,9,13].some(dx=>painted(id,attr(id,'cx')+side*dx,y))))"""
CHANGED = {
    app_cases.LEDGER: {"challenge_initial", "challenge_empty", "challenge_refunds"},
    app_cases.ILLUSTRATION: {"challenge_layering"},
}


def probes(case):
    checks = app_cases.probes(case)
    if case in CHANGED:
        old, new = (OLD_COUNTS, COUNTS) if case == app_cases.LEDGER else (OLD_LAYER, LAYER)
        for key in CHANGED[case]:
            if checks[key].count(old) != 1:
                raise ValueError("Unexpected v1 probe")
            checks[key] = checks[key].replace(old, new)
    return checks


async def render(html, checks):
    result = await application.render(html, checks)
    if result.timed_out or result.truncated or result.returncode:
        raise ValueError("Renderer failed")
    observed = json.loads(result.stdout)["checks"]
    if (
        not isinstance(observed, dict)
        or set(observed) != {*checks, "self_contained", "console_clean"}
        or any(type(value) is not bool for value in observed.values())
    ):
        raise ValueError("Invalid browser evidence")
    return observed


async def review(root, run, attempt):
    case = attempt.case
    if case not in application.CASES or attempt.fixture != application.plan(case).fixture:
        raise ValueError("Fixture mismatch")
    row = {
        "case": case,
        "trial": attempt.trial,
        "original": attempt.status,
        "reviewed": None,
        "changed_checks": {},
        "evidence": "unavailable",
    }
    if attempt.status not in ("pass", "fail") or attempt.error not in (None, "requirements"):
        row.update(evidence="outside_browser", reviewed=attempt.status)
        return row
    if case not in CHANGED:
        row.update(evidence="unchanged_rules", reviewed=attempt.status)
        return row
    folder = root / ".local/tasks" / run.id / history.valid_id(attempt.key)
    file = folder / "application.txt"
    if not file.is_file():
        return row
    if file.resolve() != file or not 0 < file.stat().st_size <= application.LIMIT:
        raise ValueError("Invalid source path or size")
    html = file.read_bytes()
    if hashlib.sha256(html).hexdigest() != attempt.outcomes.get("source_hash"):
        raise ValueError("Source mismatch")
    original = await render(html, app_cases.probes(case))
    revised = await render(html, probes(case))
    if any(attempt.checks.get(k) != v for k, v in original.items()) or any(
        revised[k] != v for k, v in original.items() if k not in CHANGED[case]
    ):
        row["evidence"] = "unstable"
        return row
    preserved = {"edit_scope"}
    if run.protocol == "application-single-v1":
        preserved.update(("complete_reply", "raw_html"))
    if set(attempt.checks) != preserved | set(original):
        raise ValueError("Missing or unexpected submission checks")
    if all(attempt.checks.values()) != (attempt.status == "pass"):
        raise ValueError("Original verdict inconsistent with checks")
    changed = {k: v for k, v in revised.items() if v != original[k]}
    passed = all((attempt.checks | changed).values())
    row.update(evidence="reproduced", reviewed="pass" if passed else "fail", changed_checks=changed)
    return row


async def report(root, rid):
    run = history.read(root, history.valid_id(rid))
    if (
        run.id != rid
        or run.protocol not in ("application-v1", "application-single-v1")
        or run.settings.get("grader") != "application-v1"
        or run.interrupted
        or run.conflicts
    ):
        raise ValueError("Expected a complete application-v1 run")
    if not await application.preflight():
        raise ValueError("Browser unavailable")
    return {
        "version": VERSION,
        "reviewer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "run_id": rid,
        "attempts": [await review(root, run, attempt) for attempt in run.attempts],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    if sys.platform != "linux" or not application.ready():
        parser.error("Use the qualified Linux guest with the pinned browser")
    print(json.dumps(asyncio.run(report(Path.cwd(), args.run_id)), sort_keys=True, indent=2))
