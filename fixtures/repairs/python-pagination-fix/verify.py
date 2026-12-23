import json
from pathlib import Path

from grader import report, run

# Keep expectations and check evaluation out of the candidate interpreter.
DRIVER = """
import json
import sys
from pagination import page

rows, limit, cursor = json.load(sys.stdin)
source = iter(map(tuple, rows))
try:
    items, after = page(source, limit, tuple(cursor) if cursor is not None else None)
except ValueError:
    print("invalid", len(list(source)))
else:
    if type(items) is not list or any(type(row) is not tuple for row in items):
        sys.exit(1)
    if after is not None and type(after) is not tuple:
        sys.exit(1)
    print(json.dumps([items, after, len(list(source))]))
"""
source = {"pagination.py": Path("pagination.py").read_bytes()}
public = {**source, "test_pagination.py": Path("test_pagination.py").read_bytes()}
events = [(0, 0), (0, 9), (2, 1), (2, 7), (2, 8), (9, 6)]


def check(limit, cursor, items, after, unread, rows=events):
    status, output = run(
        source, "python3", "-c", DRIVER, stdin=json.dumps([rows, limit, cursor]).encode()
    )
    expected = f"invalid {unread}" if limit <= 0 else json.dumps([items, after, unread])
    return status == 0 and output == (expected + "\n").encode()


report(
    existing_tests=run(
        public,
        "python3",
        "-c",
        "import unittest; r = unittest.main(module='test_pagination', exit=False).result; "
        "print('passed' if r.wasSuccessful() and r.testsRun == 3 else 'failed')",
    )
    == (0, b"passed\n"),
    tied_timestamps=check(2, (0, 0), events[1:3], (2, 1), 2),
    deleted_cursor=check(1, (2, 5), [(2, 7)], (2, 7), 1),
    final_page=check(2, (2, 7), events[4:], None, 0)
    and check(1, (9, 6), [], None, 0)
    and check(1, None, [], None, 0, rows=[]),
    bounded_iteration=check(1, None, events[:1], (0, 0), 4),
    invalid_limit=check(-1, None, [], None, 6) and check(0, None, [], None, 6),
)
