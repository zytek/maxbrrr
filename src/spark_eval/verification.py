"""A verifier can request bounded, disposable jobs, never host command execution."""

import asyncio
import json
import socket
from base64 import b64decode, b64encode
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from . import sandbox


async def _job(data: dict) -> tuple[int, bytes]:
    command = data["command"]
    if not isinstance(command, list) or command[0] not in ("go", "node", "bash", "python3"):
        raise ValueError("unexpected tool")
    if len(command) > 32 or any(not isinstance(x, str) or len(x) > 64000 for x in command):
        raise ValueError("invalid arguments")
    files = data["files"]
    if len(files) > 32:
        raise ValueError("unexpected file count")
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        work = base / "work"
        work.mkdir()
        for name, encoded in files.items():
            if name in ("", ".", "..") or "/" in name or "\x00" in name:
                raise ValueError("invalid filename")
            (work / name).write_bytes(b64decode(encoded, validate=True))
        stdin = base / "input"
        stdin.write_bytes(b64decode(data["stdin"], validate=True))
        result = await sandbox.run(
            work,
            ["/bin/bash", "-c", 'exec "$@" </input', "check", *command],
            timeout=65,
            extra_ro={"/input": stdin},
            discard=True,
        )
        if result.timed_out or result.truncated or result.returncode in (125, 126, 127):
            raise RuntimeError("unscorable candidate execution")
        return result.returncode, result.stdout


def _go_outcome(code: int, output: bytes) -> str:
    """Summarize only the requested regression. Never copy candidate output to a result."""
    action = "not_run"
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        text = event.get("Output")
        if isinstance(text, str):
            if text.startswith("panic: test timed out"):
                return "timeout"
            if text.startswith(("panic:", "fatal error:")):
                return "panic"
        if event.get("FailedBuild") or event.get("Action") == "build-fail":
            return "build_failed"
        if event.get("Test") != "TestRegression":
            continue
        if event.get("Action") == "pass":
            action = "passed" if code == 0 else "suite_failed"
        elif event.get("Action") == "fail":
            elapsed = event.get("Elapsed")
            action = (
                "failed"
                if code == 1 and type(elapsed) in (float, int) and 0 <= elapsed <= 2
                else "inconclusive"
            )
        elif event.get("Action") == "skip":
            action = "skipped"
    return action


async def _serve(listener: socket.socket, regression: dict[str, str] | None = None):
    loop = asyncio.get_running_loop()
    for _ in range(32):
        conn, _ = await loop.sock_accept(listener)
        reader, writer = await asyncio.open_unix_connection(sock=conn)
        try:
            n = int.from_bytes(await reader.readexactly(4), "big")
            if n > 4 * 1024**2:
                raise ValueError("oversized job")
            data = json.loads(await reader.readexactly(n))
            code, output = await _job(data)
            if regression is not None and "regression_test.go" in data["files"]:
                side = "original" if "-run=^TestRegression$" in data["command"] else "fixed"
                regression[side] = _go_outcome(code, output)
            writer.write(json.dumps([code, b64encode(output).decode()]).encode())
            await writer.drain()
        finally:
            writer.close()


async def verify(
    work: Path, grader: Path, *, regression: dict[str, str] | None = None
) -> sandbox.Result:
    """The verifier has no evaluator credentials. Candidates see only one job each."""
    with TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as listener:
        listener.bind(tmp + "/socket")
        listener.listen(1)
        listener.setblocking(False)
        server = asyncio.create_task(_serve(listener, regression))
        try:
            output = await sandbox.run(
                work,
                ["python3", "/grader/verify.py"],
                timeout=210,
                grader=grader,
                extra_ro={"/jobs": Path(tmp)},
            )
        finally:
            server.cancel()
            with suppress(
                asyncio.CancelledError,
                KeyError,
                IndexError,
                RecursionError,
                ValueError,
                TypeError,
                AttributeError,
                OSError,
                EOFError,
                RuntimeError,
            ):
                await server
        return output
