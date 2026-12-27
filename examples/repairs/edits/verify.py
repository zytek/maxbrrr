from pathlib import Path

from grader import report, run

source = {"tasks.py": Path("tasks.py").read_bytes()}
driver = r"""
import ast, difflib, stat
from pathlib import Path
tree=ast.parse(open("tasks.py").read())
tree.body=[node for node in tree.body if isinstance(node,ast.FunctionDef)]
MAX_FILE=512*1024
exec(compile(tree,"tasks.py","exec",flags=__import__("__future__").annotations.compiler_flag))
base,work=Path("base"),Path("work")
base.mkdir()
work.mkdir()
(base/"x").write_bytes(b"old\r\n")
"""


def check(code, answer):
    return run(source, "python3", "-c", driver + code) == (0, answer)


report(
    scoped=check(r'(work/"x").write_bytes(b"new\n");print(collect(base,work,["x"])[1])', b"True\n"),
    crlf=check(r'(work/"x").write_bytes(b"old\n");print(collect(base,work,[])[1])', b"False\n"),
    patch=check(
        """(base/"x").write_bytes(b"old")
save_patch(base,{"x":"new"},Path("patch"))
print(Path("patch").read_text(),end="")
""",
        b"--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n\\ No newline at end of file\n+new\n\\ No newline at end of file\n",
    ),
)
