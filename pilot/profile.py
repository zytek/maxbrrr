"""Lima only. Compile each source once, time fresh disposable runs separately."""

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

sys.path.insert(0, str(Path.cwd() / "pilot"))
from affinity import bounded, build_policy


async def build(source, root, policy):
    root.mkdir()
    (root / "main.go").write_text(source)
    result = await sandbox.run(
        root,
        bounded(["bash", "-ec", "cp -as /warm/. /tmp/go-cache/ && go build -p 1 -o solve main.go"]),
        timeout=20,
        lane=7,
        env={"GOMAXPROCS": "1"},
        extra_ro={"/warm": Path("warm"), "/policy": policy},
    )
    if result.returncode or result.truncated or result.timed_out:
        raise RuntimeError("profile build failed")
    # Only the compiler runs in export mode. Never export from candidate execution.
    if not (root / "solve").is_file() or (root / "solve").is_symlink():
        raise ValueError("missing executable")


async def main():
    job = json.load(sys.stdin)
    with TemporaryDirectory() as d, (Path.home() / ".pilot02-lane-7").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = Path(d) / "policy"
        policy.mkdir()
        build_policy(policy)
        roots = [Path(d) / str(i) for i in range(len(job["sources"]))]
        for root, source in zip(roots, job["sources"], strict=True):
            await build(source, root, policy)
        for size, data in enumerate(job["inputs"]):
            for root in roots:
                (root / "inputs").write_bytes(base64.b64decode(data, validate=True))
            for trial in range(7):
                for i in range(len(roots)) if trial % 2 else reversed(range(len(roots))):
                    start = time.monotonic()
                    result = await sandbox.run(
                        roots[i],
                        bounded(["bash", "-ec", "exec ./solve < inputs"]),
                        extra_ro={"/policy": policy},
                        timeout=5,
                        discard=True,
                        lane=7,
                        env={"GOMAXPROCS": "1"},
                    )
                    elapsed = time.monotonic() - start
                    if result.returncode or result.truncated or result.timed_out:
                        raise RuntimeError("profile execution failed")
                    print(
                        json.dumps(
                            [size, trial, i, elapsed, base64.b64encode(result.stdout).decode()]
                        ),
                        flush=True,
                    )


asyncio.run(main())
