import json
from pathlib import Path

from grader import report, run

source = {"report.py": Path("report.py").read_bytes()}
public = {**source, "test_report.py": Path("test_report.py").read_bytes()}
DRIVER = """
from report import pages
source = iter('abcdefgh')
batches = iter(pages(source, 3))
print(next(batches))
print(next(batches))
print(list(source))
print(list(pages(iter('abcd'), 2)))
print(list(pages(iter('abcde'), 2)))
print(list(pages(iter(''), 2)))
"""


def check(size, rows, expected):
    data = "".join(json.dumps({"rank": rank, "id": name}) + "\n" for rank, name in rows)
    return run(source, "python3", "report.py", str(size), stdin=data.encode()) == (
        0,
        expected.encode(),
    )


report(
    existing_tests=run(
        public,
        "python3",
        "-c",
        "import unittest; r = unittest.main(module='test_report', exit=False).result; "
        "print('passed' if r.wasSuccessful() and r.testsRun == 2 else 'failed')",
    )
    == (0, b"passed\n"),
    multiple_pages=run(source, "python3", "-c", DRIVER)
    == (
        0,
        (
            b"['a', 'b', 'c']\n['d', 'e', 'f']\n['g', 'h']\n"
            b"[['a', 'b'], ['c', 'd']]\n[['a', 'b'], ['c', 'd'], ['e']]\n[]\n"
        ),
    ),
    cross_page_order=check(2, [(10, "L"), (2, "S"), (-1, "X"), (4, "M")], "X\nS\nM\nL\n"),
    stable_ties=check(1, [(3, "Z"), (3, "a"), (3, "Z"), (0, "Å b! ")], "Å b! \nZ\na\nZ\n"),
    single_page=check(9, [(1, "X"), (0, "Y"), (1, "A")], "Y\nX\nA\n"),
    empty_file=check(3, [], ""),
)
