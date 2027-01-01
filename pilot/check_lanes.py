"""Guest-only affinity control. No endpoint, credentials, provider service or model."""

import asyncio
import fcntl
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path.cwd() / "pilot"))
from affinity import bounded, build_policy, capacity

sys.path.insert(0, str(Path.cwd() / "src"))
from maxbrrr import sandbox

PROBE = """
import os,sys,subprocess,time
lane=int(sys.argv[1])
if os.sched_getaffinity(0)!={lane}:
    sys.exit(2)
try:
    os.sched_setaffinity(0,set(range(8)))
except PermissionError:
    pass
else:
    sys.exit(3)
child = subprocess.run(["taskset","-cp","0-7",str(os.getpid())],capture_output=True)
if child.returncode==0 or os.sched_getaffinity(0)!={lane}:
    sys.exit(4)
print(time.monotonic_ns(),flush=True)
time.sleep(0.35)
print(time.monotonic_ns())
"""


async def check_lane(i, policy):
    with TemporaryDirectory() as d:
        result = await sandbox.run(
            Path(d),
            bounded(["python3", "-IS", "-c", PROBE, str(i)]),
            timeout=5,
            lane=i,
            discard=True,
            extra_ro={"/policy": policy},
        )
        if result.returncode or result.truncated or result.timed_out:
            raise RuntimeError(f"probe failed in lane {i} ({result.returncode})")
        start, end = map(int, result.stdout.split())
        return start, end


async def main():
    before = capacity()
    with TemporaryDirectory() as d, ExitStack() as stack:
        for i in range(8):
            lock = stack.enter_context((Path.home() / f".pilot02-lane-{i}").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = Path(d)
        build_policy(policy)
        spans = await asyncio.gather(*(check_lane(i, policy) for i in range(8)))
        overlap = min(b for _, b in spans) - max(a for a, _ in spans)
        if overlap <= 0:
            raise RuntimeError("missing eight-lane overlap")
        print(json.dumps({"before": before, "after": capacity(), "overlap_ms": overlap / 1e6}))


asyncio.run(main())
