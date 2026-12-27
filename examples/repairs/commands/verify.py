import hashlib
import json
from pathlib import Path

from grader import report, run

source = {"_pi_child.py": Path("_pi_child.py").read_bytes()}
driver = """
import sys,json
from _pi_child import _project
print(json.dumps(_project(json.load(sys.stdin)),sort_keys=True))
"""


def check(name, value, expected):
    arg = "command" if name == "bash" else "path"
    event = {
        "type": "tool_execution_start",
        "toolName": name,
        "toolCallId": "id",
        "args": {arg: value},
    }
    result = run(source, "python3", "-c", driver, stdin=json.dumps(event).encode())
    if expected is not None:
        event["testCommandV1"] = expected
    if len(value) > 512:
        event["args"][arg] = value[:447] + "…" + hashlib.sha256(value.encode()).hexdigest()
    return result == (0, (json.dumps(event, sort_keys=True) + "\n").encode())


report(
    long_test=check("bash", "echo " + "x" * 600 + " && go test ./...", True),
    ordinary=check("bash", "echo pytest_example", False)
    and check("bash", "pytest -q", True)
    and check("bash", "npm test", True)
    and check("bash", "python -m unittest", True),
    path=check("read", "pytest", None),
)
