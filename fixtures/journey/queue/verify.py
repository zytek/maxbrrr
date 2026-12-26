"""Trusted verifier. Each invocation runs in its own nested, disposable sandbox."""

import json
from pathlib import Path

from grader import report, run

source = {"jobs.py": Path("jobs.py").read_bytes()}
stage = int(Path("stage").read_text())
listing = {"list": True}
a = {"submit": "a"}
batch = {"batch": ["z", "z", "a"], "key": "r3"}


def check(commands, answers):
    code, raw = run(source, "python3", "-I", "jobs.py", stdin=json.dumps(commands).encode())
    try:
        return code == 0 and json.loads(raw) == answers
    except (ValueError, RecursionError):
        return False


checks = {
    "compatibility": check([listing, {}, listing], [[], "invalid", []]),
    "submit": check(
        [a, a, {"submit": "b-45678901234567"}, listing],
        ["ok", "ok", "ok", ["a", "a", "b-45678901234567"]],
    ),
    "invalid": check(
        [
            {"submit": "this-is-much-too-long"},
            {"submit": "A"},
            {"submit": "a\n"},
            {"submit": False},
            {"list": 1},
            {"submit": "a", "extra": 0},
            None,
            a,
            listing,
        ],
        ["invalid"] * 7 + ["ok", ["a"]],
    ),
}

if stage >= 2:
    checks.update(
        rollback=check(
            [a, dict(batch, batch=["b", "c", 1]), listing, batch, listing],
            ["ok", "invalid", ["a"], "ok", ["a", "z", "z", "a"]],
        ),
        retry=check([batch, a, batch, listing], ["ok"] * 3 + [["z", "z", "a", "a"]]),
        conflict=check(
            [batch, dict(batch, batch=["a", "z", "z"]), batch, listing],
            ["ok", "invalid", "ok", ["z", "z", "a"]],
        ),
        invalid_batch=check(
            [dict(batch, key=""), dict(batch, batch=[]), dict(batch, batch="ab"), listing],
            ["invalid"] * 3 + [[]],
        ),
    )
if stage >= 3:
    # Feed the next request only once the previous JSON response has been flushed.
    # Run the driver inside the candidate job. It sees inputs but no expected values.
    driver = """
import json, select, subprocess, sys
p = subprocess.Popen([sys.executable, "-I", "jobs.py", "--stream"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
try:
    for event in json.load(sys.stdin):
        print(json.dumps(event), file=p.stdin, flush=True)
        if not select.select([p.stdout], [], [], 2)[0]:
            sys.exit(1)
        print(p.stdout.readline(), end="")
    p.stdin.close()
    print(p.stdout.read(), end="")
    sys.exit(p.wait())
finally:
    p.kill()
"""
    commands = [batch, {"list": True, "at": 1}, batch, dict(batch, batch=[1]), a, listing]
    code, raw = run(source, "python3", "-I", "-c", driver, stdin=json.dumps(commands).encode())
    try:
        streamed = [json.loads(line) for line in raw.splitlines()]
    except (ValueError, RecursionError):
        streamed = []
    checks.update(
        history=check(
            [batch] + [dict(listing, at=i) for i in [0, 2, 3, 4, -1, True, 1.0]] + [listing],
            ["ok", [], ["z", "z"], ["z", "z", "a"]] + ["invalid"] * 4 + [["z", "z", "a"]],
        ),
        streaming=code == 0
        and streamed == ["ok", ["z"], "ok", "invalid", "ok", ["z", "z", "a", "a"]],
    )
if stage >= 4:
    first = {"batch": ["z", "a"], "key": "t"}
    checks["reproduction"] = check(
        [first, {"submit": "b"}, first, listing], ["ok", "ok", "ok", ["z", "a", "b"]]
    )
report(**checks)
