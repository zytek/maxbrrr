"""Trusted disposable Lima worker. Receives no API key or oracle."""

import asyncio
import base64
import fcntl
import hashlib
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path.cwd() / "src"))
from maxbrrr import sandbox

sys.path.insert(0, str(Path.cwd() / "pilot"))
from affinity import bounded, build_policy


async def main():
    payload = sys.stdin.buffer.read(10_000_001)
    if len(payload) > 10_000_000:
        raise ValueError("oversized job")
    job = json.loads(payload)
    if set(job) != {"answer", "lane", "sql", "inputs"}:
        raise ValueError("bad job")
    if type(job["lane"]) is not int or job["lane"] not in range(8):
        raise ValueError("lane")
    if len(job["answer"].encode()) > 256_000 or type(job["sql"]) is not bool:
        raise ValueError("source")
    lane = job["lane"]
    with (
        TemporaryDirectory() as d,
        TemporaryDirectory() as policy,
        Path.home().joinpath(f".pilot02-lane-{lane}").open("a") as lock,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = Path(d)
        sql = job["sql"]
        (path / ("answer.sql" if sql else "main.go")).write_text(job["answer"])
        (path / "inputs").write_bytes(base64.b64decode(job["inputs"], validate=True))
        driver = "query.py" if sql else "build.py"
        (path / driver).write_bytes((Path("pilot") / driver).read_bytes())
        cmd = ["python3", "-IS", driver]
        build_policy(Path(policy))
        start = time.monotonic()
        result = await sandbox.run(
            path,
            bounded(cmd),
            timeout=15,
            discard=True,
            lane=lane,
            env={"GOMAXPROCS": "1"},
            extra_ro={"/warm": Path("warm"), "/policy": Path(policy)},
        )
        print(
            json.dumps(
                {
                    "request": hashlib.sha256(payload).hexdigest(),
                    "code": result.returncode,
                    "timeout": result.timed_out,
                    "truncated": result.truncated,
                    "start": start,
                    "seconds": time.monotonic() - start,
                    "stdout": base64.b64encode(result.stdout).decode(),
                    "stderr": base64.b64encode(result.stderr[:4096]).decode(),
                }
            )
        )


asyncio.run(main())
