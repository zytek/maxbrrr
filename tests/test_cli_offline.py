"""CLI acceptance against synthetic loopback HTTP peers. No recorded engine data."""

import hashlib
import json
import os
import signal
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest
from typer.testing import CliRunner

from maxbrrr.cli import app

PRIVATE = "/home/private/synthetic/path"
SECRET = "sk-synthetic-test-key"
ENV = {"MAXBRRR_API_KEY": SECRET, "NO_COLOR": "1", "COLUMNS": "160"}
DONE = b"data: [DONE]\n\n"


def event(**fields):
    return f"data: {json.dumps(fields)}\n\n".encode()


def delta(finish=None, **fields):
    return event(choices=[{"delta": fields, "finish_reason": finish}])


def call(name, arguments):
    first = {
        "index": 0,
        "id": "test-call",
        "type": "function",
        "function": {"name": name, "arguments": arguments[:3]},
    }
    last = {"index": 0, "function": {"arguments": arguments[3:]}}
    return delta(tool_calls=[first]) + delta("tool_calls", tool_calls=[last])


def speed(index):
    # Warmup, short x3, edit x2, analysis, followup x2, tool x2.
    size = [64, 512, 512, 512, 8192, 8192, 32768, 32768, 32768, 2048, 2048][index]
    usage = {
        "prompt_tokens": size,
        "completion_tokens": 128 if 1 <= index <= 8 else 12,
        "prompt_tokens_details": {"cached_tokens": 32000 if index in (7, 8) else 0},
    }
    if index >= 9:
        payload = call("read_file", json.dumps({"path": f"module_{index - 8}.py"}))
    else:
        payload = delta("stop", content=PRIVATE)
    return payload + event(choices=[], usage=usage) + DONE


class Peer:
    def __init__(self):
        self.routes = {"/v1/models": {"data": [{"id": "demo", "root": PRIVATE}]}}
        self.gets = []
        self.posts = []
        self.reply = speed


@pytest.fixture
def peer():
    server = Peer()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            server.gets.append(self.path)
            self.send_response(200 if self.path in server.routes else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(server.routes.get(self.path)).encode())

        def do_POST(self):
            if (
                self.path != "/v1/chat/completions"
                or self.headers.get("Authorization") != f"Bearer {SECRET}"
            ):
                self.send_error(403)
                return
            server.posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(server.reply(len(server.posts) - 1))

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        server.url = f"http://127.0.0.1:{http.server_port}/v1"
        server.args = ["--url", server.url, "--model", "demo"]
        thread = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server
        finally:
            http.shutdown()
            thread.join()


def cli(root, *args, success=True):
    result = CliRunner().invoke(app, ["--root", str(root), *args], env=ENV, catch_exceptions=False)
    assert (result.exit_code == 0) == success, result.output
    assert SECRET not in result.output and PRIVATE not in result.output
    return result.output


def saved(root, previous=None):
    (path,) = [p for p in (root / "results").glob("*.json") if p.stem != previous]
    data = path.read_text()
    record = json.loads(data)
    assert record["id"] == path.stem
    report = (root / "reports" / f"{path.stem}.md").read_text()
    assert path.stem in report
    for private in [PRIVATE, SECRET, "127.0.0.1"]:
        assert private not in data + report
    return record, report


@pytest.mark.parametrize(
    ("engine", "route", "field"),
    [
        ("vllm", "/version", "max_model_len"),
        ("ninfer", "/monitor/info", "context_length"),
        ("hibana", "/get_server_info", "max_context_len"),
    ],
)
def test_engine_profile(tmp_path, peer, engine, route, field):
    peer.routes[route] = {field: 131072, "version": "simulated", "secret": SECRET}
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "local.toml").write_text(
        f'engine = "{engine}"\nurl = "{peer.url}"\nmodel = "auto"\ncontext = 262144\n'
    )
    output = json.loads(cli(tmp_path, "inspect", "--profile", "local"))
    assert output["declared"]["context"] == 262144
    assert output["observed"]["context"] == 131072
    assert peer.gets == ["/v1/models", route] and not peer.posts
    cli(tmp_path, "run", "speed", "--profile", "local")
    run, report = saved(tmp_path)
    assert run["engine"] == engine and run["model"] == "demo"
    assert run["settings"]["context"] == 262144
    assert run["evidence"]["context"] == 131072
    assert "context" in run["conflicts"]
    assert run["warmup"]["status"] == "pass" and "10/10" in report
    assert [p["max_tokens"] for p in peer.posts] == [32] + [512] * 8 + [256] * 2
    for p in peer.posts:
        assert p["stream"] and p["stream_options"]["include_usage"] and p["model"] == "demo"
        assert p["temperature"] == 0 and not p["chat_template_kwargs"]["enable_thinking"]
    attempts = run["attempts"]
    expected = ["short"] * 3 + ["edit"] * 2 + ["analysis"] + ["followup"] * 2 + ["tool"] * 2
    assert [a["case"] for a in attempts] == expected
    assert all(
        a["metrics"]["output_tokens"] == (12 if a["case"] == "tool" else 128) for a in attempts
    )
    assert all(a["metrics"]["decode_tps"] is None for a in attempts)
    assert all(a["metrics"]["cached_tokens"] == 32000 for a in attempts[6:8])
    for a in attempts[-2:]:
        assert a["checks"]["valid_call"]
        assert a["metrics"]["tool_s"] > 0 and a["metrics"]["visible_s"] is None
    prompts = [p["messages"][0]["content"] for p in peer.posts]
    assert len({p.splitlines()[0] for p in prompts}) == 9
    assert len({p.rsplit("\n", 1)[0] for p in prompts[6:9]}) == 1
    assert len(set(prompts[6:9])) == 3


def test_model_mismatch_prevents_generation(tmp_path, peer):
    output = cli(tmp_path, "run", "speed", "--url", peer.url, "--model", "absent", success=False)
    assert "model mismatch" in output
    assert peer.gets == ["/v1/models"] and not peer.posts


def test_bad_tool_cannot_replace_reference(tmp_path, peer):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "research").mkdir()
    (tmp_path / "profiles/demo.toml").write_text(f'''url="{peer.url}"
model="demo"
review="synthetic"
build="simulated"
weights="test"
reasoning="off"
''')
    (tmp_path / "research/synthetic.toml").write_text(
        '''version=1
engine="generic"
model="demo"
build="simulated"
weights="test"
sources=["simulated card","simulated template"]
template_sha256="'''
        + "a" * 64
        + """"
modes={off="off"}
behavior="Simulated endpoint with reasoning disabled"
limitations="Offline fixture"
sampling={}
"""
    )
    source = json.dumps(
        {
            "captured_at": time.time(),
            "engine": "generic",
            "template_sha256": "a" * 64,
            "launch_id": "lab01",
            "recipe": {"slots": 1},
            "thinking_budget": 12288,
            "adapter": "off",
            "model": "demo",
            "url": peer.url,
            "context": 131072,
            "weights": "test",
            "cache": "on",
            "speculation": "off",
            "reasoning": "off",
            "sampling": "greedy",
            "build": "simulated",
        }
    ).encode()
    (tmp_path / "source").write_bytes(source)
    evidence = tmp_path / "evidence.toml"
    evidence.write_text(
        f'''source = "source"
source_sha256 = "{hashlib.sha256(source).hexdigest()}"
'''
    )
    args = ["run", "speed", "-p", "demo", "--evidence", str(evidence)]
    cli(tmp_path, *args)
    first, _ = saved(tmp_path)
    a = first["id"]
    peer.posts.clear()
    peer.reply = lambda i: (call("read_file", "{") + DONE) if i == 9 else speed(i)
    cli(tmp_path, *args, success=False)
    second, report = saved(tmp_path, previous=a)
    b = second["id"]
    assert a != b and "9/10" in report
    bad, last = second["attempts"][-2:]
    assert bad["status"] == "fail" and not bad["checks"]["valid_call"]
    assert last["status"] == "pass"
    for old, new in zip(first["attempts"], second["attempts"], strict=True):
        assert old["fixture"] == new["fixture"]
        assert old["request_hash"] != new["request_hash"]
    requests = len(peer.gets), len(peer.posts)
    listing = cli(tmp_path, "history")
    assert a in listing and b in listing
    comparison = cli(tmp_path, "compare", a, b, "--save")
    assert "Matched 10" in comparison and "new failure" in comparison
    assert (tmp_path / "reports" / f"{a}-vs-{b}.md").read_text().strip() == comparison.strip()
    cli(tmp_path, "baseline", "set", a)
    assert "tool.1" in cli(tmp_path, "baseline", "set", b, success=False)
    assert cli(tmp_path, "compare", b, "--baseline") == comparison
    assert requests == (len(peer.gets), len(peer.posts))


def test_failed_warmup_keeps_unstarted_cases(tmp_path, peer):
    peer.reply = lambda _: event(error={"message": PRIVATE})
    cli(tmp_path, "run", "speed", *peer.args, success=False)
    run, report = saved(tmp_path)
    assert len(peer.posts) == 1
    assert run["warmup"]["error"] == "server_error"
    assert [a["status"] for a in run["attempts"]] == ["pending"] * 10
    assert "0/10" in report


def test_recover_after_transport_errors(tmp_path, peer):
    release = Event()

    def reply(index):
        if index == 1:
            return delta(content="partial")
        if index == 2:
            return b"data: invalid\n\n"
        if index == 3:
            release.wait(5)
            return b""
        if index == 4:
            return delta("stop", content="no usage") + DONE
        return speed(index)

    peer.reply = reply
    try:
        cli(tmp_path, "run", "speed", *peer.args, "--timeout", "0.25", success=False)
    finally:
        release.set()
    run, report = saved(tmp_path)
    assert len(peer.posts) == 11 and "7/10" in report
    attempts = run["attempts"]
    assert [a["error"] for a in attempts[:3]] == ["disconnect", "malformed", "timeout"]
    assert attempts[3]["metrics"]["output_tokens"] is None
    assert "missing_usage" in attempts[3]["flags"]
    assert attempts[-1]["status"] == "pass"


def test_interrupt_keeps_finished_active_and_pending(tmp_path, peer):
    active = Event()
    release = Event()

    def reply(index):
        if index == 2:
            active.set()
            release.wait(10)
            return b""
        return speed(index)

    peer.reply = reply
    args = ["brrr", "--root", str(tmp_path), "run", "speed", *peer.args]
    with subprocess.Popen(args, env=os.environ | ENV, stdout=subprocess.DEVNULL) as proc:
        try:
            assert active.wait(10)
            proc.send_signal(signal.SIGINT)
            assert proc.wait(timeout=5) != 0
        finally:
            release.set()
            if proc.poll() is None:
                proc.kill()
    run, report = saved(tmp_path)
    assert run["interrupted"] and "1/10" in report
    assert [a["status"] for a in run["attempts"]] == ["pass", "interrupted"] + ["pending"] * 8
    assert not list((tmp_path / ".local" / "running").glob("*.json"))


@pytest.mark.parametrize("leak", [False, True])
def test_probe_session_isolation(tmp_path, peer, leak):
    # Derive the answer only from the read result in the current conversation.
    values = {}

    def reply(index):
        messages = peer.posts[index]["messages"]
        session = messages[0]["content"].split("for module ")[1][0]
        if index < 2:
            return call("read_file", json.dumps({"path": f"src/{session}.txt"})) + DONE
        value = messages[2]["content"]
        if index < 4:
            values[session] = value
            return call("write_file", json.dumps({"content": f"release={value}"})) + DONE
        reasoning = values["b"] if leak and session == "a" else PRIVATE
        return delta(reasoning_content=reasoning) + delta("stop", content=value) + DONE

    peer.reply = reply
    cli(tmp_path, "run", "agent-probe", *peer.args, success=not leak)
    run, report = saved(tmp_path)
    assert values["a"] != values["b"] and len(peer.posts) == 6
    assert all(
        p["max_tokens"] == 32768 and p["thinking_budget_tokens"] == 24576 for p in peer.posts
    )
    assert run["settings"]["timeout_s"] == 1200
    assert run["evidence"]["previous_time_limit"] == 90
    assert "Previous limits" in report
    for i, (session, other) in enumerate([("a", "b"), ("b", "a")]):
        read, edit, resume = [p["messages"] for p in peer.posts[i::2]]
        assert values[session] not in json.dumps(read)
        assert values[session] in json.dumps(edit)
        assert values[other] not in json.dumps(resume)
        assert resume[: len(edit)] == edit and edit[: len(read)] == read
        assert edit[2]["role"] == "tool" and edit[2]["tool_call_id"] == "test-call"
        assert values[session] not in json.dumps(run) + report
    steps = run["attempts"]
    assert [a["case"] for a in steps] == [
        "read-a",
        "read-b",
        "edit-a",
        "edit-b",
        "resume-a",
        "resume-b",
    ]
    assert all(a["metrics"]["tool_s"] > 0 for a in steps[:4])
    assert steps[4]["checks"]["correct"]
    assert steps[4]["checks"]["isolated"] == (not leak)
    assert steps[4]["error"] == ("session_leak" if leak else None)
    assert steps[5]["status"] == "pass"
    assert ("5/6" if leak else "6/6") in report


def test_failed_read_blocks_dependent_probe_steps(tmp_path, peer):
    peer.reply = lambda _: call("read_file", '{"path":"src/unrelated.txt"}') + DONE
    cli(tmp_path, "run", "agent-probe", *peer.args, success=False)
    run, report = saved(tmp_path)
    assert len(peer.posts) == 2 and "0/6" in report
    assert all(a["status"] == "fail" for a in run["attempts"][:2])
    assert all(a["error"] == "missing_prerequisite" for a in run["attempts"][2:])


def test_private_replay_is_offline(tmp_path, peer):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "local.toml").write_text(f'url="{peer.url}"\nmodel="demo"\n')
    cli(tmp_path, "record", "--profile", "local")
    path = next((tmp_path / ".local/recordings").glob("*.json"))
    assert SECRET not in path.read_text() and peer.url not in path.read_text()
    assert json.loads(cli(tmp_path, "replay", str(path)))["visible"]
    assert len(peer.posts) == 1
    assert not (tmp_path / "results").exists()


def test_review_diagnostic_runs_are_separate(tmp_path, peer, monkeypatch):
    from pathlib import Path
    from shutil import copytree

    from maxbrrr import pi, tasks

    name = "go-leases-clean"
    src = Path(__file__).parents[1] / "fixtures" / "analysis" / name
    copytree(src, tmp_path / "fixtures" / "analysis" / name)
    peer.routes["/v1/models"]["data"][0]["max_model_len"] = 131072
    replies = iter(['{"verdict":"clean","findings":[]}', "bad", "bad", "bad"])

    async def simulated_pi(*args, **kwargs):
        return pi.PiResult(None, {"elapsed_s": 1, "output_tokens": 5}, next(replies), b"")

    async def ready(language):
        return True

    monkeypatch.setattr(pi, "run_pi", simulated_pi)
    monkeypatch.setattr(tasks, "ready", ready)
    args = ["run", "task", name, *peer.args]
    cli(tmp_path, *args)
    a = saved(tmp_path)[0]["id"]
    cli(tmp_path, *args, success=False)
    b = saved(tmp_path, previous=a)[0]["id"]
    assert "recheck" in cli(tmp_path, "compare", a, b)
    cli(tmp_path, "recheck", a, b, "--side", "candidate", *peer.args, success=False)
    campaigns = [json.loads(path.read_text()) for path in (tmp_path / "results").glob("*.json")]
    (diagnostic,) = [r for r in campaigns if r["parent"] == b]
    assert diagnostic["protocol"] == "diagnostic-v1"
    assert [a["trial"] for a in diagnostic["attempts"]] == [1, 2]
    assert all(a["status"] == "fail" for a in diagnostic["attempts"])


def test_failed_requests_are_never_silently_retried(tmp_path, peer):
    def fallback(i):
        if i in (6, 9):
            return event(error={"message": "retry without tools or reduce context"}) + DONE
        return speed(i)

    peer.reply = fallback
    cli(tmp_path, "run", "speed", *peer.args, success=False)
    r, _ = saved(tmp_path)
    assert len(peer.posts) == 11
    assert len(peer.posts[6]["messages"][0]["content"]) > 50000
    assert "tools" in peer.posts[9]
    assert [a["case"] for a in r["attempts"] if a["status"] != "pass"] == ["analysis", "tool"]
    assert "failed_prefix" in r["attempts"][6]["flags"]


@pytest.mark.parametrize(
    ("flags", "seed"), [(("--seed", "0"), 0), (("--unseeded",), None), ((), 123)]
)
def test_run_seed_override_is_request_intent(tmp_path, peer, flags, seed):
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    profile = profiles / "demo.toml"
    original = f'url="{peer.url}"\nmodel="demo"\n[sampling]\ntop_k=20\nseed=123\n'
    profile.write_text(original)
    cli(tmp_path, "run", "agent-probe", "-p", "demo", *flags, success=False)
    run, _ = saved(tmp_path)
    assert peer.posts and all(p.get("seed") == seed and p["top_k"] == 20 for p in peer.posts)
    assert ("seed" in peer.posts[0]) == (seed is not None)
    assert run["settings"].get("seed") == seed
    assert bool(run["settings"].get("seed_override")) == bool(flags)
    assert "seed" not in run["evidence"]
    assert profile.read_text() == original


def test_seed_options_rejected_before_connection(tmp_path, peer):
    cli(tmp_path, "run", "speed", *peer.args, "--seed", "3", success=False)
    cli(tmp_path, "run", "full", *peer.args, "--seed", "3", "--unseeded", success=False)
    assert not peer.gets


def test_application_browser_required_before_generation(peer, tmp_path, monkeypatch):
    from maxbrrr import application

    monkeypatch.setattr(application, "BUNDLE", tmp_path / "absent")
    for suite in ("application", "application-single"):
        output = cli(tmp_path, "run", suite, *peer.args, success=False)
        assert "ops/lima/browser.sh" in output and not peer.posts


@pytest.mark.parametrize("original", [False, True])
def test_single_application_suite_runs_offline(peer, tmp_path, original):
    from maxbrrr import app_cases, application

    if not application.ready():
        pytest.skip("requires pinned optional Lima Chromium")
    cases = list(application.CASES)
    peer.reply = lambda i: (
        delta("stop", content=app_cases.reference(cases[i]))
        + event(choices=[], usage={"prompt_tokens": 1024, "completion_tokens": 1200})
        + DONE
    )
    cli(
        tmp_path,
        "run",
        "application-single",
        *(["--original", "--limit", "2048", "--thinking-budget", "1024"] if original else []),
        *peer.args,
    )
    run, report = saved(tmp_path)
    assert run["settings"]["grader"] == "application-v2" and "Application checks" in report
    assert len(peer.posts) == len(run["attempts"]) == 6
    thinking = 1024 if original else 24576
    assert run["settings"]["thinking_budget_tokens"] == thinking
    assert all(post["thinking_budget_tokens"] == thinking for post in peer.posts)
    assert all(post["max_tokens"] == (2048 if original else 32768) for post in peer.posts)
    assert all(
        a["status"] == "pass" and a["metrics"]["phase_version"] == 1 for a in run["attempts"]
    )
    assert "app-ledger" in report and "<script>" not in report


def test_application_budget_guard(tmp_path, peer):
    for suite, budget in [("screen", "100"), ("application-single", "2048")]:
        cli(
            tmp_path,
            "run",
            suite,
            "--limit",
            "2048",
            "--thinking-budget",
            budget,
            *peer.args,
            success=False,
        )
    assert not peer.gets and not peer.posts


def test_pi_app_limit_restricted(tmp_path, peer):
    for suite, limit in [("screen", 32768), ("application", 65536), ("application-single", 32768)]:
        cli(tmp_path, "run", suite, "--pi-app-limit", str(limit), *peer.args, success=False)
    assert not peer.gets and not peer.posts
