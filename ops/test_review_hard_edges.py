import review_hard_edges as audit

from maxbrrr import sandbox


def test_missing_descendants_do_not_upgrade_a_grade():
    base = {"pkg/name:Test": "assertion"}
    fixed = {"pkg/name:Test": "pass", "pkg/name:Test/child": "pass"}
    assert audit.evidence([base, fixed, fixed])["only_below_failed_ancestor"]
    assert not audit.evidence([base, fixed, base])["only_below_failed_ancestor"]
    assert not audit.evidence([{"pkg/name:Test": "pass"}, fixed, fixed])[
        "only_below_failed_ancestor"
    ]
    assert not audit.evidence([base, dict(fixed, Other="pass"), dict(fixed, Other="pass")])[
        "only_below_failed_ancestor"
    ]


def test_mixed_errors_are_diagnostic_only():
    result = sandbox.Result(1, b'MAXBRRR_TESTS=[["f::a","error"],["f::b","assertion"]]', b"")
    assert audit.recorded(result, {"f": b""}, False, {}) == {"f::a": "error", "f::b": "assertion"}
    assert audit.recorded(result, {}, False, {}) == {}
    assert audit.recorded(result, {"f": b""}, True, {}) == {}
