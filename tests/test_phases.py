import json

from spark_eval import phases, pi, sandbox, stream
from spark_eval.domain import Attempt


def test_arrivals_and_transitions():
    s = stream._Stream()
    for t, delta in enumerate(
        [
            {"reasoning": "a"},
            {"reasoning_content": "b"},
            {"content": "x"},
            {"content": "y"},
            {"reasoning": "c", "content": "z"},
            {"tool_calls": [{"function": {"name": "bash"}}]},
            {"tool_calls": [{"function": {"arguments": "{}"}}]},
        ],
        1,
    ):
        s.event({"choices": [{"delta": delta}]}, float(t), None)
    s.result.finish = "stop"
    metrics = s.complete(8.0).metrics
    assert [
        metrics["phase_" + name + "_s"] for name in ("wait", "reasoning", "answer", "other", "call")
    ] == [1, 1, 1, 3, 1]
    assert "reasoning_content" not in json.dumps(metrics)
    a = Attempt(case="a", metrics=metrics, status="pass")
    assert phases.report([a]) and phases.comparison([(a, a)])
    assert not phases.comparison([(a, Attempt(case="a", status="pass"))])


def test_absent_and_partial():
    p = phases.Payload()
    p.add(1, False, True, False)
    assert phases.aggregate([p])["phase_answer_s"] is None
    assert phases.aggregate([p, phases.Payload()]) == {}
    assert phases.aggregate([p, p])["phase_wait_s"] == 2
    assert phases.union([(3, 6), (1, 4), (2, 3), (7, 8)]) == 6


def test_failure_recovery_and_coverage():
    events = [
        {
            "type": "tool_execution_start",
            "toolName": "bash",
            "toolCallId": "a",
            "args": {"command": "pytest"},
            "testCommandV1": True,
        },
        {"type": "tool_execution_end", "toolCallId": "a", "isError": True},
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "done"}],
                "stopReason": "stop",
            },
        },
        {"type": "agent_settled", "aborted": False},
    ]
    trace = b"".join(
        str(i * 10**9).encode() + b"\t" + json.dumps(e).encode() + b"\n"
        for i, e in enumerate(events, 1)
    )
    result = sandbox.Result(0, trace, b"")
    payload = phases.Payload()
    payload.add(0.1, False, True, False)
    coverage = pi._Coverage(validated=1, payloads=[payload])
    metrics = pi._summarize(result, 0, 5, sent=[b"1"], coverage=coverage).metrics
    assert metrics["phase_recovery_s"] == 2 and metrics["phase_tools_s"] == 1
    assert (
        "phase_wait_s"
        not in pi._summarize(result, 0, 5, sent=[b"1", b"2"], coverage=coverage).metrics
    )


def test_coalesced_payloads_and_newer_measurements():
    p = phases.Payload()
    for _ in range(3):
        p.add(0.3, False, True, False)
    assert phases.aggregate([p])["phase_answer_s"] is None
    older = Attempt(case="a", metrics=phases.aggregate([p]))
    newer = Attempt(case="b", metrics={"phase_version": 2, "phase_wait_s": 12345})
    assert "12345" not in str(phases.report([older, newer]))


def test_matched_time_and_output_use_same_denominators():
    def row(elapsed, tokens):
        return Attempt(
            case="a",
            status="pass",
            metrics={"phase_version": 1, "elapsed_s": elapsed, "output_tokens": tokens},
        )

    report = "\n".join(
        phases.comparison([(row(10, 100), row(5, 25)), (row(50, None), row(100, 50))])
    )
    assert (
        "0.50× A’s summed" in report and "0.25× the output" in report and "0.50× A’s rate" in report
    )
