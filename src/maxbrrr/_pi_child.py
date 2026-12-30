"""Entrypoint run by the sandbox's isolated Python, with no host credentials."""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class RelayServer(HTTPServer):
    def handle_error(self, request, client_address):
        # A downstream disconnect can race Python finalization on the daemon
        # thread. socketserver's default traceback takes buffered stderr's lock.
        # Leave a private diagnostic without using that lock or echoing payloads.
        try:
            os.write(2, f"Pi relay exception: {type(sys.exception()).__name__}\n".encode())
        except OSError:
            pass  # The diagnostic pipe may already have closed.


class Relay(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Even malformed requests must avoid the daemon's buffered stderr.
        # Do not log request lines, headers or client-controlled arguments.
        return

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        size = int(self.headers["Content-Length"])
        with socket.socket(socket.AF_UNIX) as upstream:
            upstream.connect("/control/socket")
            upstream.sendall(size.to_bytes(4, "big") + self.rfile.read(size))
            with upstream.makefile("rb", buffering=0) as response:
                shutil.copyfileobj(response, self.wfile)


def _short(text: str, limit: int = 512) -> str:
    """Bound a private preview while retaining distinct long tool arguments."""
    if not isinstance(text, str):
        raise TypeError
    if len(text) <= limit:
        return text
    digest = hashlib.sha256(text.encode(errors="replace")).hexdigest()
    return text[: limit - 65] + "…" + digest


def is_test_command(command: str) -> bool:
    return bool(
        re.search(
            r"(?:^|\s)(?:pytest|go test|npm test|python3? -m unittest|make test|vitest|bash test\S*)(?:\s|$)",
            command,
        )
    )


def _counts(usage: dict) -> dict:
    return {
        key: usage[key]
        for key in ("input", "output", "cacheRead", "cacheWrite", "reasoning")
        if type(usage.get(key)) is int and 0 <= usage[key] < 2**53
    }


def _project(event: dict) -> dict | None:
    """Retain bounded evidence. Never reserialize arbitrary subtrees from Pi."""
    kind = event["type"]
    out = {"type": kind}
    if kind == "compaction_start":
        out["threshold"] = event.get("reason") == "threshold"
    elif kind in ("session", "auto_retry_start"):
        return out
    elif kind == "message_start" and event["message"]["role"] == "user":
        out["message"] = {"role": "user"}
    elif kind == "message_end" and event["message"]["role"] == "assistant":
        message = event["message"]
        reason = _short(message["stopReason"], 128)
        summary = {
            "role": "assistant",
            "stopReason": reason,
            "usage": _counts(message.get("usage") or {}),
            "content": [],
        }
        for key in ("model", "provider", "thinkingLevel"):
            if isinstance(message.get(key), str):
                summary[key] = _short(message[key], 128)
        if reason in ("stop", "length"):
            answer = "".join(p["text"] for p in message["content"] if p["type"] == "text")
            if len(answer) > 262144:
                out["answerTruncated"] = True
            summary["content"] = [{"type": "text", "text": answer[:262144]}]
        out["message"] = summary
    elif kind in ("tool_execution_start", "tool_execution_end"):
        out["toolCallId"] = _short(event["toolCallId"], 256)
        if kind == "tool_execution_start":
            name = out["toolName"] = _short(event["toolName"], 128)
            arg = "command" if name == "bash" else "path"
            value = event["args"].get(arg)
            if arg == "command" and isinstance(value, str):
                out["testCommandV1"] = is_test_command(value)
            out["args"] = (
                {arg: _short(value, 512 if arg == "command" else 4096)}
                if isinstance(value, str)
                else {}
            )
        else:
            out["isError"] = event["isError"] is not False
            for part in event.get("result", {}).get("content", []):
                if part.get("type") == "text":
                    out["preview"] = _short(part["text"])
                    break
    elif kind == "compaction_end":
        result = event.get("result")
        out["succeeded"] = isinstance(result, dict) and not event.get("aborted")
        if isinstance(result, dict) and out["succeeded"]:
            out["result"] = {"usage": _counts(result.get("usage") or {})}
            for key in ("tokensBefore", "estimatedTokensAfter"):
                if type(result.get(key)) is int and 0 <= result[key] < 2**53:
                    out["result"][key] = result[key]
    elif kind == "agent_settled":
        out["aborted"] = event["aborted"] is not False
    else:
        return None
    return out


def _records(lines):
    """Emit first delta per kind and last payload, with their original arrival times."""
    seen = set()
    pending = None
    for line in lines:
        # The sandbox and parent share CLOCK_MONOTONIC.
        stamp = time.monotonic_ns()
        event = json.loads(line)
        if event["type"] == "message_update":
            delta = event["assistantMessageEvent"]
            kind = delta["type"]
            if kind in ("text_delta", "thinking_delta", "toolcall_delta") and delta.get("delta"):
                record = {
                    "type": "message_update",
                    "assistantMessageEvent": {"type": kind, "delta": True},
                }
                if kind in seen:
                    pending = (stamp, record)
                    continue
                seen.add(kind)
                pending = None
            elif kind == "toolcall_end":
                record = {"type": "message_update", "assistantMessageEvent": {"type": kind}}
            else:
                continue
        else:
            record = _project(event)
            if record is None:
                continue
        if pending:
            yield pending
            pending = None
        yield stamp, record
    if pending:
        yield pending


def _stream(lines, target):
    for stamp, event in _records(lines):
        data = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode(errors="replace")
        target.write(str(stamp).encode() + b"\t" + data + b"\n")
        target.flush()


def _prepare_fixture(control: Path, work: Path) -> None:
    # Only the two flat core panels opt in. Set mtimes in the actual sandbox
    # after tmpfs import and before the agent can create files or edit them.
    if (control / "panel-fixture-v1").is_file():
        for path in (work, *work.iterdir()):
            os.utime(path, (946684800, 946684800), follow_symlinks=False)


def main():
    _prepare_fixture(Path("/control"), Path("/work"))
    with RelayServer(("127.0.0.1", 0), Relay) as relay:
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        config = Path("/tmp/agent")
        config.mkdir()
        provider = json.loads(Path("/control/provider").read_text())
        provider["baseUrl"] = f"http://127.0.0.1:{relay.server_port}/v1"
        (config / "models.json").write_text(json.dumps({"providers": {"maxbrrr": provider}}))
        settings = {
            "cacheWarming": "off",
            "retry": {"enabled": False, "provider": {"maxRetries": 0}},
            "compaction": {"reserveTokens": provider["models"][0]["maxTokens"]},
        }
        reserve = Path("/control/reserve")
        if reserve.exists():
            settings["compaction"] = {"reserveTokens": int(reserve.read_text())}
        (config / "settings.json").write_text(json.dumps(settings))
        with (
            Path("/control/prompt").open() as prompt,
            subprocess.Popen(sys.argv[1:], stdin=prompt, stdout=subprocess.PIPE) as pi,
        ):
            assert pi.stdout
            _stream(pi.stdout, sys.stdout.buffer)
            return pi.wait()


if __name__ == "__main__":
    sys.exit(main())
