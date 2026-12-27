import json
from pathlib import Path

from grader import report, run

source = {"_pi_child.py": Path("_pi_child.py").read_bytes()}
driver = """
import json, sys
from _pi_child import _project
print(json.dumps(_project(json.load(sys.stdin)), sort_keys=True))
"""


def check(kind, fields, expected):
    event = json.dumps({"type": kind, **fields}).encode()
    output = json.dumps({"type": kind, **expected}, sort_keys=True) + "\n"
    return run(source, "python3", "-c", driver, stdin=event) == (0, output.encode())


report(
    preserve_session=check("session", {}, {}),
    threshold=check("compaction_start", {"reason": "threshold"}, {"threshold": True})
    and check("compaction_start", {"reason": "overflow"}, {"threshold": False}),
    aborted=check(
        "compaction_end", {"aborted": True, "result": {"summary": "omit"}}, {"succeeded": False}
    ),
)
