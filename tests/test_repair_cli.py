"""Real Pi, isolated write tool and independent verification against a local stub."""

import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

from maxbrrr.cli import app


@pytest.mark.parametrize("correct", [True, False])
def test_controlled_pi(tmp_path, correct, monkeypatch):
    monkeypatch.delenv("MAXBRRR_API_KEY", raising=False)
    repairs = tmp_path / "fixtures/repairs"
    source = Path(__file__).parents[1] / "fixtures/repairs"
    name = "python-pagination-fix"
    task = repairs / name
    shutil.copytree(source / name, task)
    solved = tmp_path / "reference"
    shutil.copytree(task / "workspace", solved)
    if correct:
        subprocess.run(["git", "apply", task / "reference.patch"], cwd=solved, check=True)
    content = (solved / "pagination.py").read_text()
    bodies = []

    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"id":"fake","max_model_len":131072}]}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            bodies.append(body)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if len(bodies) == 1:
                args = json.dumps({"path": "pagination.py", "content": content})
                delta = {
                    "tool_calls": [
                        {
                            "id": "call_one",
                            "index": 0,
                            "type": "function",
                            "function": {"name": "write", "arguments": args},
                        }
                    ]
                }
                finish = "tool_calls"
            else:
                delta = {"content": "done"}
                finish = "stop"
            for event in [
                {"choices": [{"index": 0, "delta": {"role": "assistant"}}]},
                {"choices": [{"index": 0, "delta": delta}]},
                {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 2500,
                        "completion_tokens": 120,
                        "total_tokens": 2620,
                    },
                },
            ]:
                self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            args = [
                "--root",
                str(tmp_path),
                "run",
                "task",
                name,
                "--url",
                f"http://127.0.0.1:{server.server_port}/v1",
                "--model",
                "fake",
                "--original",
                "--timeout",
                "20",
            ]
            if correct:
                args.extend(["--seed", "42"])
            result = CliRunner().invoke(app, args)
        finally:
            server.shutdown()
            thread.join()
    assert result.exit_code == (0 if correct else 1), (result.output, result.exception)
    assert len(bodies) == 2
    assert all(body.get("seed") == (42 if correct else None) for body in bodies)
    if correct:
        assert "Effective server seed unverified" in result.output
    assert bodies[-1]["messages"][-1]["role"] == "tool"
    record = json.loads(next((tmp_path / "results").glob("*.json")).read_text())
    row = record["attempts"][0]
    assert row["status"] == ("pass" if correct else "fail"), row
    assert row["checks"]["tied_timestamps"] == correct
    assert row["metrics"]["output_tokens"] == 240
    private = tmp_path / ".local/tasks" / record["id"] / (name + ".1")
    assert (private / "workspace").exists() != correct
    assert (private / "changes.patch").exists()
    assert (private / "trace.bin").exists()
    assert "next_cursor" not in json.dumps(record)
    preview = CliRunner().invoke(app, ["--root", str(tmp_path), "cleanup", "--days", "0"])
    assert record["id"] in preview.output and private.exists()
    cleanup = CliRunner().invoke(
        app, ["--root", str(tmp_path), "cleanup", "--days", "0", "--apply"]
    )
    assert cleanup.exit_code == 0 and not private.exists()
