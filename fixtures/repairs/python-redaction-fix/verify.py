import json
from pathlib import Path

from grader import report, run

source = {"scrub.py": Path("scrub.py").read_bytes()}
driver = """
import sys,json
from scrub import scrub
def ids(x):
    if isinstance(x,dict):
        return {id(x)}.union(*(ids(v) for v in x.values()))
    if isinstance(x,list):
        return {id(x)}.union(*(ids(v) for v in x))
    return set()
x=json.load(sys.stdin)
y=scrub(x)
print(json.dumps([x,y,bool(ids(x)&ids(y))]))
"""


def check(value, expected, *, independent=False):
    code, raw = run(source, "python3", "-c", driver, stdin=json.dumps(value).encode())
    return code == 0 and any(
        raw == (json.dumps([value, expected, shared]) + "\n").encode()
        for shared in ([False] if independent else [False, True])
    )


mask = "[hidden]"
keep = {"toKen": "x", "api_key": "y", "cookieJar": True, "token ": 0}
data = [{"items": [None, {"TOKEN": ["demo"], "ok": 2}]}]
plain = {"a": [1, {}, [{"b": False}]]}
scalars = [None, True, 0, 4.5, '{"token":4}']
report(
    existing_tests=run(
        {**source, "test_scrub.py": Path("test_scrub.py").read_bytes()},
        "python3",
        "-m",
        "unittest",
    )[0]
    == 0,
    nested=check(data, [{"items": [None, {"TOKEN": mask, "ok": 2}]}]),
    key_policy=check(
        {**keep, "CoOkie": None, "API-KEY": {"x": 1}}, {**keep, "CoOkie": mask, "API-KEY": mask}
    ),
    independent_copy=check(plain, plain, independent=True),
    scalars=all(check(x, x) for x in scalars),
)
