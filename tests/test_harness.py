"""Pi treatment behavior against offline request fixtures and real Pi on Linux."""

import asyncio
import json

import pytest

from spark_eval import harness, pi


def _request(*calls):
    return {
        "tools": ["unchanged"],
        "messages": [
            {
                "role": "assistant",
                "tool_calls": [
                    {"id": key, "function": {"name": name, "arguments": json.dumps(args)}}
                    for key, name, args, _ in calls
                ],
            },
            *[{"role": "tool", "tool_call_id": key, "content": text} for key, _, _, text in calls],
        ],
    }


def test_numbered_joins_by_id_and_counts_history_once():
    args = {"path": "a", "offset": 3}
    cases = [
        ("ok", "read", args, "A\n\nA\n"),
        ("b", "bash", args, "A"),
        ("e", "read", args, "ENOENT: no such file"),
        ("e2", "read", args, "Offset 3 is beyond end of file (1 lines total)"),
        ("invalid", "read", dict(args, offset=False), "A"),
        ("unknown", "read", args, [{"type": "text", "text": "A"}]),
        ("ambiguous", "read", args, "A"),
        ("ambiguous", "write", args, "A"),
    ]
    with harness.activate("numbered"):
        t = harness.Treatment()
    assert harness.Treatment().name == "stock"
    for _ in range(2):
        data = _request(*cases)
        data["messages"][1:] = reversed(data["messages"][1:])
        assert t.apply(data)
        assert data["messages"][-1]["content"] == "3 | A\n4 | \n5 | A\n"
        assert [m["content"] for m in data["messages"][1:-1]] == [a[3] for a in reversed(cases[1:])]
    assert t.offered == 2 and t.validated == 0
    assert t.metrics("", None)["numbered_reads"] == 1
    assert t.metrics("", None)["skipped_reads"] == 4


@pytest.mark.parametrize(
    "notice",
    [
        "[Showing lines 1-2 of 2801. Use offset=3 to continue.]",
        "[Showing lines 1-2 of 3 (50.0KB limit). Use offset=3 to continue.]",
        "[2 more lines in file. Use offset=3 to continue.]",
    ],
)
def test_number_pagination(notice):
    assert harness._number("one\n\n\n" + notice, 1) == "1 | one\n2 | \n\n" + notice
    assert harness._number("one\n\n\n" + notice, 2) is None


def test_schema_has_no_answer_and_cannot_be_set_by_sandbox():
    raw = json.dumps(
        {
            "model": "controlled",
            "stream": True,
            "messages": [{"role": "user", "content": "x"}],
            "response_format": {"type": "secret"},
        }
    ).encode()
    original = pi._request(raw, {})
    assert "response_format" not in original
    with harness.activate("schema"):
        t = harness.Treatment(review=True)
        assert not t.apply(original)  # compact
        original["tools"] = ["read", "bash", "edit", "write"]
        assert not harness.Treatment().apply(original)  # repair
        assert t.apply(original)
    spec = original["response_format"]["json_schema"]
    assert spec["strict"] and spec["schema"]["properties"]["verdict"]["enum"] == [
        "clean",
        "defects",
    ]
    assert original["tools"] == ["read", "bash", "edit", "write"]
    answer = '{"verdict":"clean","findings":[]}'
    assert t.metrics(answer, "stop")["schema_valid"] is None
    t.validated = 1
    assert t.metrics(answer, "length")["schema_valid"] is None
    assert t.metrics(answer, "stop")["schema_valid"] == 1
    assert t.metrics(answer.replace("{", '{"verdict":"clean",'), "stop")["schema_valid"] == 0
    assert harness.fingerprint("numbered") != harness.fingerprint("schema")
    with pytest.raises(ValueError), harness.activate("../personal"):
        pass


@pytest.mark.parametrize("variant", harness.VARIANTS)
async def test_real_pi_read_then_answer(tmp_path, variant):
    requests = []
    answer = '{"verdict":"clean","findings":[]}'

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        n = int(head.lower().split(b"content-length: ")[1].split(b"\r")[0])
        body = json.loads(await reader.readexactly(n))
        requests.append(body)
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
        )
        if len(requests) == 1:
            args = {"path": "foo", "offset": 3, "limit": 2}
            delta = {
                "tool_calls": [
                    {
                        "id": "call1",
                        "index": 0,
                        "type": "function",
                        "function": {"name": "read", "arguments": json.dumps(args)},
                    }
                ]
            }
            reason = "tool_calls"
        else:
            delta = {"content": answer}
            reason = "stop"
        for chunk in [
            {"choices": [{"index": 0, "delta": {"role": "assistant"}}]},
            {"choices": [{"index": 0, "delta": delta}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
            {
                "choices": [],
                "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
            },
        ]:
            writer.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        writer.write(b"data: [DONE]\n\n")
        await writer.drain()
        writer.close()

    (tmp_path / "foo").write_text("one\n\nthree\n\nfive\n")
    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
        with harness.activate(variant):
            result = await pi.run_pi(
                tmp_path,
                "hello",
                url=url,
                model="stub",
                context=131072,
                reasoning="off",
                timeout=10,
                review=True,
            )
    assert not result.error and result.text == answer
    assert len(requests) == 2
    for request in requests:
        assert ("sample.txt" in json.dumps(request["messages"])) == (variant == "example")
        assert ("response_format" in request) == (variant == "schema")
        assert {t["function"]["name"] for t in request["tools"]} == {
            "read",
            "bash",
            "edit",
            "write",
        }
    actual = requests[-1]["messages"][-1]["content"]
    prefix = "3 | three\n4 | " if variant == "numbered" else "three\n"
    assert actual == prefix + "\n\n[2 more lines in file. Use offset=5 to continue.]"
    if variant == "stock":
        assert "harness_offered" not in result.metrics
    elif variant in ("schema", "example"):
        assert result.metrics["harness_validated"] == 2 and result.metrics["schema_valid"] == 1
    else:
        assert result.metrics["harness_validated"] == result.metrics["numbered_reads"] == 1


def test_example_is_review_only_and_keeps_tools_and_history():
    req = {
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "first"},
            {"role": "user", "content": "second"},
        ],
        "tools": ["read"],
    }
    with harness.activate("example"):
        assert not harness.Treatment().apply(req)
        assert req["messages"][1]["content"] == "first"
        assert harness.Treatment(review=True).apply(req)
    assert req["tools"] == ["read"] and "response_format" not in req
    assert req["messages"][0]["content"] == "sys" and req["messages"][2]["content"] == "second"
    *_, clean, defect = req["messages"][1]["content"].splitlines()
    assert json.loads(clean)["verdict"] == "clean" and json.loads(defect)["verdict"] == "defects"
