import io
import shutil

import pytest

from spark_eval import sandbox
from spark_eval import test_quality as tq
from spark_eval.domain import Attempt


@pytest.mark.slow
async def test_real_pytest_quality(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "src").mkdir()
    (base / "src/api.py").write_text("value = 1")
    candidate = tmp_path / "candidate"
    shutil.copytree(base, candidate)
    (candidate / "src/api.py").write_text("value = 2")
    reference = tmp_path / "reference"
    shutil.copytree(candidate, reference)
    (reference / "src/api.py").write_text("value = 2.0")
    for test, expected in [
        ("assert value == 2", ("assertion", "pass", "pass")),
        ("assert value", ("pass", "pass", "pass")),
        ("assert str(value) == '2'", ("assertion", "pass", "assertion")),
        ("assert value == 3", ("assertion", "assertion", "assertion")),
        ("raise RuntimeError", ("invalid", "invalid", "invalid")),
    ]:
        a = Attempt(case="repo-py-example")
        log = io.BytesIO()
        await tq.score(
            a,
            base,
            candidate,
            reference,
            {"tests/test_api.py": f"from api import value\ndef test_value(): {test}".encode()},
            log,
        )
        assert tuple(a.outcomes.values()) == expected, log.getvalue()[:600]
        assert a.metrics["test_quality"] == int(expected == ("assertion", "pass", "pass"))
    a = Attempt(case="repo-py-example")
    await tq.score(a, base, candidate, reference, {}, io.BytesIO())
    assert a.metrics["test_quality"] == 0 and a.outcomes["tests_base"] == "missing"


def test_invalid_test_evidence():
    files = {"tests/test_api.py": b""}
    for result in [
        sandbox.Result(1, b"SPARK_TESTS=[]", b""),
        sandbox.Result(1, b'SPARK_TESTS=[["other::test_x","assertion"]]', b""),
        sandbox.Result(1, b"SPARK_TESTS=invalid", b""),
        sandbox.Result(1, b"", b"", timed_out=True),
        sandbox.Result(1, b"", b"", truncated=True),
    ]:
        assert tq.classify(result, files, False)[0] not in ("pass", "assertion")
    with pytest.raises(RuntimeError):
        tq.classify(sandbox.Result(125, b"", b""), files, False)


def test_go_subtests_and_invalid_evidence():
    import json

    files = {"interp/new_test.go": b"func TestNew(t *testing.T) {}"}

    def event(action, child=False, output=""):
        return json.dumps(
            {
                "Action": action,
                "Package": "github.com/benhoyt/goawk/interp",
                "Test": "TestNew" + ("/nested" if child else ""),
                "Output": output,
            }
        ).encode()

    def classify(records, code=1):
        return tq.classify(sandbox.Result(code, b"\n".join(records), b""), files, True)

    start = [event("run"), event("run", True)]
    end = [event("fail", True), event("fail")]
    state, ids = classify([*start, event("output", True, "new_test.go:42: private evidence"), *end])
    assert state == "assertion" and len(ids) == 2
    assert classify([event("run"), event("pass")], 0)[1].keys() != ids.keys()
    for events in [
        start + end,
        start + [event("skip", True), event("pass")],
        [event("run", True), event("pass", True)],
        start + [event("output", True, "panic: bad")] + end,
    ]:
        assert classify(events)[0] == "invalid"
    assert classify([event("build-fail")])[0] == "compile_error"
    files["interp/main_test.go"] = b"func TestMain(m *testing.M) {}"
    assert classify([event("run"), event("pass")], 0)[0] == "invalid"


async def test_private_events_never_published(tmp_path, monkeypatch):
    async def stub(*args, **kwargs):
        return sandbox.Result(
            0,
            b'SPARK_TESTS=[["tests/test_demo.py::test_sensitive[private_marker]","pass"]]',
            b"private_marker",
        )

    monkeypatch.setattr(sandbox, "run", stub)
    a = Attempt(case="repo-py-demo")
    await tq.score(a, tmp_path, tmp_path, tmp_path, {"tests/test_demo.py": b""}, io.BytesIO())
    assert a.outcomes["tests_candidate"] == "pass"
    assert "private_marker" not in a.model_dump_json() + tq.summary([a])
