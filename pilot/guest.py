"""Trusted disposable Lima worker. Receives no API key or oracle."""

import asyncio
import base64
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
exec /tmp/solution < inputs
"""


async def main():
    job = json.load(sys.stdin)
    lane = job["lane"]
    with TemporaryDirectory() as d:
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
