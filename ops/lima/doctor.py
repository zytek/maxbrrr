"""Offline qualification. Run from a staged checkout via the benchmark SSH login."""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import pwd
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from spark_eval import sandbox

HERE = Path(__file__).resolve().parent
GIB = 1024**3


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def identity():
    require(pwd.getpwuid(os.getuid()).pw_name == "benchmark", "SSH as benchmark")
    require(output("id", "-Gn") == "benchmark", "remove additional guest groups")
    require(not os.environ.get("SSH_AUTH_SOCK"), "disable agent forwarding")
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    require(
        not any(
            line.split(" - ")[1].split()[0] in {"virtiofs", "9p", "nfs", "nfs4"} for line in mounts
        ),
        "recreate a plain guest without shared mounts",
    )
    stamp = Path("/var/lib/spark-eval/recipe").read_text()
    for name in ("provision.sh", "runner.yaml", "toolchain.lock"):
        digest = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        require(f"{digest}  {name}\n" in stamp, f"guest recipe differs at {name}")
    packages = {}
    for line in (HERE / "toolchain.lock").read_text().splitlines():
        if line.startswith("#") or not line:
            continue
        key, value = line.split()
        if key == "deb":
            package, version = value.split("=")
            packages[package] = output("dpkg-query", "-W", "-f=${Version}", package)
            require(packages[package] == version, f"requalify package {package}")
        elif key == "kernel":
            require(platform.release() == value, "requalify guest kernel")
        elif value.startswith("/"):
            with Path(value).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            require(key == digest, f"restore pinned {value}")
    for timer in ("apt-daily.timer", "apt-daily-upgrade.timer"):
        require(
            output("systemctl", "show", "-p", "UnitFileState", "--value", timer) == "disabled",
            f"disable {timer}",
        )
    source = hashlib.sha256()
    for path in sorted(
        [
            Path("uv.lock"),
            Path("pyproject.toml"),
            *Path("src/spark_eval").rglob("*.py"),
            Path("ops/lima/doctor.py"),
        ]
    ):
        source.update(path.as_posix().encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return {
        "source_sha256": source.hexdigest(),
        "recipe_sha256": hashlib.sha256(stamp.encode()).hexdigest(),
        "packages": packages,
        "uv": output("/usr/bin/uv", "--version"),
        "kernel": platform.release(),
        "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    }


def capacity(width):
    memory = next(
        int(line.split()[1]) * 1024
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )
    free = shutil.disk_usage(".").free
    cores = len(os.sched_getaffinity(0))
    raw = Path("/proc/self/cgroup").read_text().strip()
    require(raw.startswith("0::/"), "use a unified cgroup v2 hierarchy")
    group = raw.removeprefix("0::/")
    cgroup = Path("/sys/fs/cgroup") / group
    while cgroup != Path("/sys/fs/cgroup"):
        quota, period = (cgroup / "cpu.max").read_text().split()
        if quota != "max":
            cores = min(cores, int(quota) / int(period))
        cgroup = cgroup.parent
    require(cores >= 2 * width, "allocate two vCPUs per worker")
    require(memory >= (1 + 2 * width) * GIB, "free guest RAM or reduce width")
    require(free >= (1 + width) * GIB, "free guest disk space")
    pressure = {}
    for metric in ("cpu", "io", "memory"):
        path = Path("/proc/pressure") / metric
        pressure[metric] = path.read_text().splitlines() if path.exists() else "unavailable"
    return {"cores": cores, "available_bytes": memory, "disk_free_bytes": free, "psi": pressure}


# sandbox.run verifies every scope's cgroup limits before it enters Bubblewrap.
PROBE = """
test ! -e /home
test ! -e /Users
test -z "${SSH_AUTH_SOCK-}"
test "$(command -v pi)" = /usr/bin/pi
test "$(command -v go)" = /usr/bin/go
if unshare -Ur true 2>/dev/null; then exit 1; fi
/usr/bin/python3 -IS - <<'CHECK'
import os, socket, time
for path, mb in [('/tmp', 512), ('/work', 64)]:
    fs = os.statvfs(path)
    assert fs.f_blocks * fs.f_frsize == mb * 1024**2
    if path == '/work':
        assert fs.f_files == 4096
assert [name for _, name in socket.if_nameindex()] == ['lo']
print(time.monotonic_ns())
CHECK
python3 --version
bash --version | head -1
node --version
echo 'const ok: boolean = true; if (!ok) process.exit(1)' > check.ts
node check.ts
go version
pi --version
echo ok > exported
"""


async def worker(quick):
    with tempfile.TemporaryDirectory(dir=".") as temp:
        work = Path(temp) / "work"
        work.mkdir()
        script = PROBE
        if not quick:
            script += 'printf "package main\\nfunc main() {}\\n" > check.go\ngo run check.go\n'
        script += "sleep .3; python3 -IS -c 'import time; print(time.monotonic_ns())'"
        result = await sandbox.run(work, ["bash", "-ec", script], timeout=90)
        require(
            not result.returncode and not result.timed_out and not result.truncated,
            "sandbox failed, check user systemd and pinned tools: "
            + result.stderr.decode(errors="replace")[-512:],
        )
        require((work / "exported").read_text() == "ok\n", "workspace export failed")
        lines = result.stdout.decode().splitlines()
        return int(lines[0]), int(lines[-1]), lines[1:-1]


async def overlap(width, quick):
    intervals = await asyncio.gather(*(worker(quick) for _ in range(width)))
    elapsed = min(end for _, end, _ in intervals) - max(start for start, _, _ in intervals)
    require(elapsed > 0, "workers did not overlap, reduce width or investigate contention")
    return {"overlap_ms": elapsed // 1_000_000, "tools": intervals[0][2]}


def qualify():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, choices=[1, 2, 4], default=1)
    parser.add_argument("--quick", action="store_true", help="omit cold Go builds and pytest")
    args = parser.parse_args()
    checks = {}
    report = {"width": args.width, "quick": args.quick, "checks": checks}
    step = "identity"
    try:
        checks[step] = identity()
        step = "capacity"
        checks[step] = capacity(args.width)
        step = "isolation_and_tools"
        checks[step] = asyncio.run(overlap(args.width, args.quick))
        step = "integration"
        checks[step] = (
            "skipped"
            if args.quick
            else output(
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-m",
                "not slow",
                "tests/test_sandbox.py",
                "tests/test_pi.py",
                "tests/test_repair_cli.py",
                "tests/test_fixtures.py",
            )
        )
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        checks[step] = {"failed": str(error), "details": getattr(error, "output", "")[-2048:]}
        report["ok"] = False
    else:
        report["ok"] = True
    payload = json.dumps(report, indent=2)
    Path("doctor.json").write_text(payload + "\n")
    print(payload)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(qualify())
