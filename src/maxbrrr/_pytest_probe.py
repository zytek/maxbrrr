"""Run only in the sandbox. Report actual call-phase assertions, not collection failures."""

import json
import sys

import pytest


class Results:
    def __init__(self):
        self.events = []

    def pytest_runtest_logreport(self, report):
        if report.skipped or hasattr(report, "wasxfail"):
            self.events.append([report.nodeid, "skipped"])

    def pytest_runtest_makereport(self, item, call):
        if call.when == "call":
            result = "pass"
            if call.excinfo:
                result = "assertion" if call.excinfo.type is AssertionError else "error"
            self.events.append([item.nodeid, result])
        elif call.excinfo:
            self.events.append([item.nodeid, "error"])


if __name__ == "__main__":
    results = Results()
    status = pytest.main(
        ["-q", "--tb=short", "-p", "no:cacheprovider", "--", *sys.argv[1:]], plugins=[results]
    )
    print("MAXBRRR_TESTS=" + json.dumps(results.events))
    sys.exit(status)
