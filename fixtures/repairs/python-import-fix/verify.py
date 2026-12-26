import json
from pathlib import Path

from grader import report, run

source = {"catalog.py": Path("catalog.py").read_bytes()}
public = {**source, "test_catalog.py": Path("test_catalog.py").read_bytes()}
initial = {"old": 3, "keep": 7}
history = [["old", 3]]
DRIVER = """
import json
import sys
from catalog import apply_batch
stock, audit, records = json.load(sys.stdin)
audit = list(map(tuple, audit))
rows = iter(map(tuple, records))
try:
    result = apply_batch(stock, audit, rows)
    if type(result) is not int:
        sys.exit(1)
except ValueError as exc:
    result = str(exc)
if not all(type(entry) is tuple for entry in audit):
    sys.exit(1)
print(json.dumps([result, stock, audit, len(list(rows))], sort_keys=True))
"""


def check(rows, result, stock, audit, unread=0):
    data = json.dumps([initial, history, rows]).encode()
    expected = json.dumps([result, stock, audit, unread], sort_keys=True)
    return run(source, "python3", "-c", DRIVER, stdin=data) == (0, (expected + "\n").encode())


updates = [["old", 0], ["XX-7", 4], ["Č", 0], ["XX-7", 9]]
batch = [["old", i] for i in range(63)] + [["add", 9], ["oops", -1], ["tail", 4]]
report(
    existing_tests=run(
        public,
        "python3",
        "-c",
        "import unittest; r = unittest.main(module='test_catalog', exit=False).result; "
        "print('passed' if r.wasSuccessful() and r.testsRun == 2 else 'failed')",
    )
    == (0, b"passed\n"),
    late_error=check(batch, "row 65", initial, history, 1),
    invalid_first=check([["oops", -1], ["new", 1]], "row 1", initial, history, 1),
    mixed_updates=check(updates, 4, {**initial, "old": 0, "XX-7": 9, "Č": 0}, history + updates),
    invalid_numbers=all(
        check([["sku", x]], "row 1", initial, history) for x in (True, False, 2.0, "3")
    ),
    empty=check([], 0, initial, history),
)
