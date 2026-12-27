"""Offline checks for the application corpus. These never execute HTML."""

import re
from html.parser import HTMLParser

import pytest

from spark_eval import app_cases


class _Document(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids = set()
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        assert tag not in {"link", "iframe", "embed", "object", "base"}
        for k, v in attrs:
            assert k not in {"src", "srcset", "href", "xlink:href"}
            if k == "id":
                assert v and v not in self.ids
                self.ids.add(v)
        if tag == "script":
            self.scripts += 1


def test_corpus():
    assert set(app_cases.CASES) == {
        "app-ledger",
        "app-warehouse",
        "app-scheduler",
        "app-physics",
        "app-network",
        "app-illustration",
    }
    assert app_cases.CASES.keys() == app_cases.DESCRIPTIONS.keys() == app_cases.MUTATIONS.keys()
    assert sum(len(app_cases.probes(case)) for case in app_cases.CASES) == 42


@pytest.mark.parametrize("case", app_cases.CASES)
def test_calibration_pages(case):
    good = app_cases.reference(case)
    bad = app_cases.partial(case)
    old, new, failed = app_cases.MUTATIONS[case]
    assert good.count(old) == 1
    assert good != bad and good.replace(old, new) == bad
    assert failed.startswith("challenge_") and failed in app_cases.probes(case)
    for html in good, bad:
        doc = _Document()
        doc.feed(html)
        doc.close()
        assert doc.scripts == 1
        assert doc.ids and len(html.encode()) <= 512 * 1024


@pytest.mark.parametrize("case,prompt", app_cases.CASES.items())
def test_ordered_diagnostics(case, prompt):
    probes = app_cases.probes(case)
    descriptions = app_cases.DESCRIPTIONS[case]
    assert "index.html" in prompt
    assert list(probes) == list(descriptions)
    assert next(iter(probes)).startswith("control_")
    assert len(set(descriptions.values())) == len(probes)
    for key, expression in probes.items():
        assert re.fullmatch(r"(control|challenge)_[a-z0-9_]+", key)
        assert descriptions[key].isprintable() and descriptions[key].strip()
        assert expression.strip() and key not in prompt
    probes.clear()
    assert list(app_cases.probes(case)) == list(descriptions)
