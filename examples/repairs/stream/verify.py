import json
from pathlib import Path

from grader import report, run

source = {"stream.py": Path("stream.py").read_bytes()}
driver = """
import ast,json,sys
tree=ast.parse(open("stream.py").read())
tree.body=[node for node in tree.body if isinstance(node,ast.FunctionDef)]
exec(compile(tree,"stream.py","exec",flags=__import__("__future__").annotations.compiler_flag))
print(_actionable(json.load(sys.stdin)))
"""


def check(expected, identity="id", kind="function", name="read", arguments="{}"):
    call = {"id": identity, "type": kind, "function": {"name": name, "arguments": arguments}}
    return run(source, "python3", "-c", driver, stdin=json.dumps(call).encode()) == (
        0,
        f"{expected}\n".encode(),
    )


report(
    valid=check(True),
    identity=check(False, identity="") and check(False, kind="other"),
    shape=check(False, name="") and check(False, arguments="[1]") and check(False, arguments="{"),
)
