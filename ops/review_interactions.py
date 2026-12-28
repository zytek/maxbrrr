"""Reproduce the v2 application review, then test ambiguous controls in the v1 briefs."""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

import regrade_applications as base

from maxbrrr import app_cases, application, history

VERSION = "application-review-v3"
WAREHOUSE = app_cases.WAREHOUSE
NETWORK = app_cases.NETWORK
RULES = {
    WAREHOUSE: {
        "challenge_walk": (
            "+text('remaining')!==8-i",
            "!(text('remaining')===String(8-i)||(i===8&&text('remaining')==='-'))",
        ),
        "challenge_ship": ("text('remaining')==='0'", "['0','-'].includes(text('remaining'))"),
        "control_reset": ("text('remaining')==='0'", "['0','-'].includes(text('remaining'))"),
    },
    NETWORK: {
        key: ("input('weight',cost);click(a);click(b)", "click(a);click(b);input('weight',cost)")
        for key in (
            "challenge_shortest",
            "challenge_add",
            "challenge_disconnect",
            "challenge_atomic",
        )
    },
}


def probes(case):
    checks = app_cases.probes(case)
    for key, (old, new) in RULES[case].items():
        if checks[key].count(old) != 1:
            raise ValueError("Unexpected v1 probe")
        checks[key] = checks[key].replace(old, new)
    return checks


async def alternative(root, run, attempt, row):
    case = attempt.case
    if case not in RULES or row["evidence"] != "unchanged_rules":
        return
    folder = root / ".local/tasks" / run.id / history.valid_id(attempt.key)
    file = folder / "application.txt"
    row.update(evidence="unavailable", reviewed=None)
    if not file.is_file():
        return
    if file.resolve() != file or not 0 < file.stat().st_size <= application.LIMIT:
        raise ValueError("Invalid source path or size")
    html = file.read_bytes()
    if hashlib.sha256(html).hexdigest() != attempt.outcomes.get("source_hash"):
        raise ValueError("Source mismatch")
    original = await base.render(html, app_cases.probes(case))
    if any(attempt.checks.get(k) != v for k, v in original.items()):
        row.update(evidence="unstable")
        return
    preserved = {"edit_scope"}
    if run.protocol == "application-single-v1":
        preserved.update(("complete_reply", "raw_html"))
    if set(attempt.checks) != preserved | set(original):
        raise ValueError("Missing or unexpected submission checks")
    if all(attempt.checks.values()) != (attempt.status == "pass"):
        raise ValueError("Inconsistent original status")
    row.update(evidence="reproduced", reviewed=attempt.status)
    if all(original.values()):
        return
    # Use one complete interaction sequence. Never combine successes from two pages.
    revised = await base.render(html, probes(case))
    if not all(revised.values()) or not all(attempt.checks[k] for k in preserved):
        return
    if not all(
        original[k]
        for k in original
        if k not in RULES[case] and not (case == NETWORK and k == "challenge_restore")
    ):
        return
    if revised != await base.render(html, probes(case)):
        row.update(evidence="unstable", reviewed=None)
        return
    changes = {key: value for key, value in revised.items() if value != original[key]}
    row.update(evidence="alternative_reproduced", reviewed="pass", changed_checks=changes)


async def report(root, rid):
    result = await base.report(root, rid)
    run = history.read(root, rid)
    for attempt, row in zip(run.attempts, result["attempts"], strict=True):
        await alternative(root, run, attempt, row)
    code = Path(base.__file__).read_bytes() + Path(__file__).read_bytes()
    result.update(version=VERSION, reviewer_sha256=hashlib.sha256(code).hexdigest())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    if sys.platform != "linux" or not application.ready():
        parser.error("Use the qualified Linux guest with the pinned browser")
    print(json.dumps(asyncio.run(report(Path.cwd(), args.run_id)), sort_keys=True, indent=2))
