from pathlib import Path

import pytest

from maxbrrr import app_cases, application, sandbox, single, tasks


@pytest.mark.skipif(not application.ready(), reason="requires pinned optional Lima Chromium")
@pytest.mark.parametrize("case", application.CASES)
async def test_reference_and_mutation(tmp_path, case):
    for submit in (app_cases.reference, app_cases.partial):
        work = tmp_path / submit.__name__
        work.mkdir()
        (work / "index.html").write_text(submit(case))
        a = application.plan(case)
        await application.grade(a, tmp_path, work, tmp_path)
        assert a.status in ("pass", "fail"), a.error
        assert (tmp_path / "before.jpg").read_bytes()[:2] == b"\xff\xd8"
        assert (tmp_path / "after.jpg").read_bytes()[:2] == b"\xff\xd8"
        failed = [k for k, v in a.checks.items() if not v]
        if submit is app_cases.reference:
            assert not failed, failed
        else:
            assert app_cases.MUTATIONS[case][2] in failed, failed


def test_plans(tmp_path):
    plans = single.plan("application-single", 2, 123)
    agent = tasks.select(tmp_path, "application", None, 2)
    assert "application-single" not in single.cases()
    assert len(plans) == 12 and all(a.cap == 123 for a in plans)
    assert [(a.key, a.fixture) for a in plans] == [(a.key, a.fixture) for a in agent]


async def test_strict_scope(tmp_path, monkeypatch):
    folder = tmp_path / "work"
    folder.mkdir()
    f = folder / "index.html"
    a = application.plan(app_cases.LEDGER)
    f.symlink_to(Path(__file__))
    await application.grade(a, tmp_path, folder, tmp_path)
    assert a.status == "fail" and not a.checks["edit_scope"]
    f.unlink()
    f.write_text("<html>")

    async def broken(*args, **kwargs):
        assert kwargs["discard"] and "/browser" in kwargs["extra_ro"]
        return sandbox.Result(0, b'{"checks":{"fake":true}}', b"")

    monkeypatch.setattr(sandbox, "run", broken)
    await application.grade(a, tmp_path, folder, tmp_path)
    assert a.status == "error" and "fake" not in a.checks


@pytest.mark.skipif(not application.ready(), reason="requires pinned optional Lima Chromium")
async def test_controls_and_external_fetch(tmp_path):
    assert await application.preflight()
    case = app_cases.WAREHOUSE
    work = tmp_path / "work"
    work.mkdir()
    (work / "index.html").write_text(
        app_cases.reference(case)
        + """<script>
        document.querySelectorAll("button").forEach(button=>button.disabled=true)
        fetch("https://example.invalid/blocked").catch(()=>{})
    </script>"""
    )
    a = application.plan(case)
    await application.grade(a, tmp_path, work, tmp_path)
    assert a.status == "fail"
    assert not a.checks["challenge_fifo"]
    assert not a.checks["self_contained"]


@pytest.mark.skipif(not application.ready(), reason="requires pinned optional Lima Chromium")
async def test_one_shot_with_simulated_endpoint_and_replay(tmp_path):
    import json

    import httpx

    from maxbrrr import config, gallery, history, replay
    from maxbrrr.domain import Run

    requests = []

    def handler(req):
        body = json.loads(req.content)
        requests.append(body)
        if len(requests) == 3:
            return httpx.Response(503)
        content = app_cases.reference(app_cases.LEDGER)
        choice = {
            "delta": {"content": content},
            "finish_reason": "stop" if len(requests) == 1 else "length",
        }
        event = {"choices": [choice]}
        if len(requests) == 4:
            event["usage"] = {"completion_tokens": 4097}
            choice["finish_reason"] = "stop"
        return httpx.Response(
            200,
            content=b"data: " + json.dumps(event).encode() + b"\n\ndata: [DONE]\n\n",
        )

    profile = config.Profile(url="http://test.invalid/v1", model="model", reasoning="low")
    parent = None
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for i in range(4):
            run = Run(
                profile="test",
                engine="generic",
                evaluator="test",
                model="model",
                protocol="application-single-v1",
                settings={
                    "grader": "application-v1",
                    "limit": 4096,
                    "mapped_effort": "low",
                    "timing": "sse-read-v2",
                },
                attempts=single.plan("application-single", 1, 4096)[:1],
            )
            with await replay.prepare(tmp_path, run, parent, client, profile):
                await single.run(tmp_path, run, client, profile, 3, lambda: None)
            a = run.attempts[0]
            if i == 3:
                assert a.error == "over_cap" and "limit" in run.conflicts
            assert a.status == ["pass", "fail", "error", "error"][i], (a.status, a.error)
            assert (
                requests[-1]["max_tokens"] == 4096
                and requests[-1]["chat_template_kwargs"]["reasoning_effort"] == "low"
            )
            assert app_cases.CASES[a.case] in requests[-1]["messages"][0]["content"]
            assert requests[-1] == requests[0]
            if not i:
                path = gallery.build(tmp_path, [run])
                assert (path.parent / "0.html").read_text().count("data:image/jpeg;base64,") == 2
                history.atomic(
                    tmp_path / "results" / (run.id + ".json"), run.model_dump_json(), create=True
                )
                parent = run.id


@pytest.mark.skipif(not application.ready(), reason="requires pinned optional Lima Chromium")
@pytest.mark.parametrize("budget", ["legacy", "large", "unified"])
async def test_real_pi_application_with_loopback(tmp_path, budget):
    from maxbrrr import quality_budget

    large = budget != "legacy"
    unified = budget == "unified"
    import asyncio
    import json

    from maxbrrr import config, gallery
    from maxbrrr.domain import Run

    case = app_cases.LEDGER
    requests = []

    async def serve(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        size = int(head.lower().split(b"content-length: ")[1].split(b"\r")[0])
        requests.append(json.loads(await reader.readexactly(size)))
        first = len(requests) == 1
        args = {"path": "index.html", "content": app_cases.reference(case)}
        call = {
            "id": "write1",
            "index": 0,
            "type": "function",
            "function": {"name": "write", "arguments": json.dumps(args)},
        }
        delta = {"tool_calls": [call]} if first else {"content": "Done."}
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
        )
        for chunk in (
            {"choices": [{"index": 0, "delta": delta}]},
            {
                "choices": [
                    {"index": 0, "delta": {}, "finish_reason": "tool_calls" if first else "stop"}
                ]
            },
            {
                "choices": [],
                "usage": {"prompt_tokens": 100, "completion_tokens": 900, "total_tokens": 1000},
            },
        ):
            writer.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        writer.write(b"data: [DONE]\n\n")
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
        profile = config.Profile(
            url=f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1",
            context=131072,
            model="model",
            reasoning="low",
        )
        run = Run(
            profile="test",
            engine="generic",
            evaluator="test",
            model="model",
            protocol="application-v1",
            settings={"grader": "application-v1", "timing": "pi-json-v1"},
            attempts=tasks.select(tmp_path, "application", case, 1),
        )
        if unified:
            run.settings.update(grader=app_cases.GRADER, **quality_budget.settings(agent=True))
        elif large:
            run.settings.update(pi_output_limit=32768, thinking_budget_tokens=12288)
        await tasks.agent(tmp_path, run, profile, 1200 if unified else 20, lambda: None)
        assert all(req["max_tokens"] == (32768 if large else 16384) for req in requests)
        assert all(
            req.get("thinking_budget_tokens") == (24576 if unified else 12288 if large else None)
            for req in requests
        )
        assert run.attempts[0].cap == (32768 if large else 16384)
    a = run.attempts[0]
    assert len(requests) == 2 and a.status == "pass", (a.error, a.checks)
    assert a.metrics["phase_requests"] == 2
    path = gallery.build(tmp_path, [run])
    card = (path.parent / "0.html").read_text()
    assert "tool_execution_end  write" in card and "Trial " in card
    assert card.count("data:image/jpeg;base64,") == 2


def test_budget_covered_by_replay_contract(tmp_path):
    from maxbrrr import replay
    from maxbrrr.domain import Run

    run = Run(
        profile="test",
        engine="generic",
        model="model",
        evaluator="test",
        protocol="application-single-v1",
        settings={
            "grader": app_cases.GRADER,
            "timeout_s": 600.0,
            "limit": 32768,
            "thinking_budget_tokens": 12288,
        },
        attempts=single.plan("application-single", 1, 32768),
    )
    bundle = replay.Bundle(entropy="1" * 64, contract=replay._contract(run))
    args = replay._options(tmp_path, run, bundle)
    assert args[args.index("--thinking-budget") + 1] == "12288"
    run.settings["thinking_budget_tokens"] = 13927
    with pytest.raises(replay.ReplayError):
        replay._options(tmp_path, run, bundle)


@pytest.mark.parametrize("case", [app_cases.WAREHOUSE, app_cases.NETWORK])
async def test_live_alternate_requires_full_repeated_sequence(case, monkeypatch):
    strict = {key: True for key in app_cases.probes(case)}
    original = strict.copy()
    lost = next(iter(app_cases.REVIEW_CHECKS[case]))
    original[lost] = False
    calls = []

    async def observe(html, probes):
        calls.append(probes)
        return answers.pop(0), {}

    monkeypatch.setattr(application, "_observe", observe)
    a = application.plan(case)
    answers = [original, strict, strict]
    assert (await application._evaluate(a, b""))[0] == strict
    assert a.outcomes["strict_status"] == "fail"
    assert a.outcomes["strict_" + lost] == "fail"
    assert calls == [
        app_cases.probes(case),
        app_cases.reviewed_probes(case),
        app_cases.reviewed_probes(case),
    ]
    b = application.plan(case)
    answers = [original, strict, original]
    with pytest.raises(ValueError, match="Unstable"):
        await application._evaluate(b, b"")
    answers = [original, {**strict, next(iter(strict)): False}]
    assert (await application._evaluate(b, b""))[0] == original
    b.checks["complete_reply"] = False
    answers = [original]
    assert (await application._evaluate(b, b""))[0] == original


@pytest.mark.skipif(not application.ready(), reason="requires pinned optional Lima Chromium")
@pytest.mark.parametrize("case", list(app_cases.REVIEW_CHECKS))
async def test_live_review_accepts_valid_variants(tmp_path, case):
    page = app_cases.reference(case)
    if case == app_cases.LEDGER:
        page = page.replace("el(k).textContent=v;", "el(k).textContent=k+': '+v;")
    elif case == app_cases.ILLUSTRATION:
        page = page.replace(
            "</svg>", '<path d="M176 275V335M442 275V335" stroke="#edf" stroke-width="4"/></svg>'
        )
    elif case == app_cases.WAREHOUSE:
        page = page.replace("remaining:path.length", "remaining:path.length||'-'")
    else:
        start = page.index("const edge=pair(selected,name)")
        end = page.index("if(cost===0)", start)
        page = (
            page[:start]
            + """const edge=pair(selected,name);
        selected='';
        el('weight').value=graph[edge]||0;
        el('weight').onchange=()=>{
        const cost=el('weight').valueAsNumber;"""
            + page[end:]
        ).replace("render()\n  };", "render()\n    };\n  };")
    work = tmp_path / "work"
    work.mkdir()
    (work / "index.html").write_text(page)
    a = application.plan(case)
    await application.grade(a, tmp_path, work, tmp_path)
    assert a.status == "pass" and a.outcomes["strict_status"] == "fail"
    assert all(a.checks.values())


def test_pi_app_budget_contract(tmp_path):
    from maxbrrr import replay
    from maxbrrr.domain import Run

    run = Run(
        profile="test",
        engine="generic",
        model="model",
        evaluator="test",
        protocol="application-v1",
        settings={
            "grader": app_cases.GRADER,
            "timeout_s": 600.0,
            "pi_output_limit": 32768,
            "thinking_budget_tokens": 12288,
        },
        attempts=tasks.select(tmp_path, "application", None, 1),
    )
    bundle = replay.Bundle(entropy="1" * 64, contract=replay._contract(run))
    args = replay._options(tmp_path, run, bundle)
    assert args[args.index("--thinking-budget") + 1] == "12288"
    from maxbrrr import history

    assert "12288 tokens within 32768 per reply" in history.report(run)
    assert args[args.index("--pi-app-limit") + 1] == "32768"
    run.settings["pi_output_limit"] = 16384
    with pytest.raises(replay.ReplayError):
        replay._options(tmp_path, run, bundle)


@pytest.mark.parametrize("suite", ["application", "application-single"])
def test_unified_app_replay_uses_only_shared_limits(tmp_path, suite):
    from maxbrrr import quality_budget, replay, single
    from maxbrrr.domain import Run

    agent = suite == "application"
    run = Run(
        profile="test",
        engine="generic",
        model="model",
        evaluator="test",
        protocol=suite + "-v1",
        settings={
            "grader": app_cases.GRADER,
            "reasoning": "xhigh",
            "timing": "pi-json-v1" if agent else "sse-read-v2",
            **quality_budget.settings(agent=agent),
        },
        attempts=tasks.select(tmp_path, suite, None, 1)
        if agent
        else single.plan(suite, 1, 32768, None),
    )
    args = replay._options(
        tmp_path, run, replay.Bundle(entropy="1" * 64, contract=replay._contract(run))
    )
    assert "--unified" in args
    assert "--thinking-budget" not in args and "--pi-app-limit" not in args
