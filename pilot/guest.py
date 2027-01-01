"""Trusted disposable Lima worker. Receives no API key or oracle."""

import asyncio
import base64
import fcntl
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path.cwd() / "src"))
from maxbrrr import sandbox

GO = """set -eu
cp -as /warm/. /tmp/go-cache/ || exit 125
go build -p 1 -o /tmp/solution main.go || exit 120
/tmp/solution < inputs || exit 121
"""


async def main():
    job = json.loads(sys.stdin.buffer.read(10_000_001))
    if type(job["lane"]) is not int or job["lane"] not in range(8):
        raise ValueError("lane")
    if len(job["answer"].encode()) > 256_000 or type(job["sql"]) is not bool:
        raise ValueError("source")
    lane = job["lane"]
    with TemporaryDirectory() as d, Path.home().joinpath(f".pilot02-lane-{lane}").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = Path(d)
        sql = job["sql"]
        (path / ("answer.sql" if sql else "main.go")).write_text(job["answer"])
        (path / "inputs").write_bytes(base64.b64decode(job["inputs"], validate=True))
        if sql:
            (path / "query.py").write_bytes(Path("pilot/query.py").read_bytes())
        cmd = ["python3", "-IS", "query.py"] if sql else ["bash", "-c", GO]
        start = time.monotonic()
        result = await sandbox.run(
            path,
            cmd,
            timeout=12,
            discard=True,
            lane=lane,
            env={"GOMAXPROCS": "1"},
            extra_ro={"/warm": Path("warm")},
        )
        print(
            json.dumps(
                {
                    "code": result.returncode,
                    "timeout": result.timed_out,
                    "truncated": result.truncated,
                    "seconds": time.monotonic() - start,
                    "stdout": base64.b64encode(result.stdout).decode(),
                    "stderr": base64.b64encode(result.stderr[:4096]).decode(),
                }
            )
        )


asyncio.run(main())
