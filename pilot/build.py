"""Inside bwrap only. Keep launch errors distinct from program exit codes."""

import subprocess
import sys
import time

start = time.monotonic()
try:
    subprocess.run(["cp", "-as", "/warm/.", "/tmp/go-cache/"], check=True, timeout=3)
    build = subprocess.run(
        ["go", "build", "-p", "1", "-o", "/tmp/solution", "main.go"],
        timeout=10,
        check=False,
    )
    if build.returncode:
        sys.exit(120 if build.returncode == 1 else 125)
    with open("inputs", "rb") as source:
        run = subprocess.run(
            ["/tmp/solution"],
            stdin=source,
            timeout=max(0.01, 12 - (time.monotonic() - start)),
            check=False,
        )
    sys.exit(121 if run.returncode else 0)
except subprocess.TimeoutExpired:
    sys.exit(122)
except (OSError, subprocess.CalledProcessError):
    sys.exit(125)
