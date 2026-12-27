import json
from pathlib import Path

from grader import report, run

source = {"research.py": Path("research.py").read_bytes()}
driver = """
import ast,json,sys
tree=ast.parse(open("research.py").read())
tree.body=[node for node in tree.body if isinstance(node,ast.FunctionDef) and not node.decorator_list]
exec(compile(tree,"research.py","exec",flags=__import__("__future__").annotations.compiler_flag))
print(json.dumps(distinct_levels(json.load(sys.stdin))))
"""


def check(modes, answer):
    return run(source, "python3", "-c", driver, stdin=json.dumps(modes).encode()) == (
        0,
        (json.dumps(answer) + "\n").encode(),
    )


report(
    alias=check({"medium": "high", "high": "high", "low": "low"}, ["low", "high"]),
    order=check(
        {"xhigh": "xhigh", "low": "xhigh", "high": "high", "off": "off"}, ["off", "xhigh", "high"]
    ),
    unknown=check({"other": "high", "high": "", "medium": "low"}, ["medium"]),
)
