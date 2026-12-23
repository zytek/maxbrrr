"""Run Pi or a grader in an isolated Linux process tree.

Callers supply fresh, disposable directories, never a checkout or home directory.
All mounts, commands and environment overrides are trusted harness inputs. Anything
passed to a run (including sockets and command arguments) is visible to that run.
"""

import asyncio
import math
import os
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_OUTPUT_LIMIT = 4 * 1024 * 1024  # per stream
_GO = Path.home() / ".local/share/mise/installs/go/1.26.11"
_ENV = {
    "PATH": "/opt/go/bin:/usr/bin:/bin",
    "HOME": "/tmp/home",
    "SHELL": "/bin/bash",
    "LANG": "C.UTF-8",
    "TZ": "UTC",
    "TERM": "dumb",
    "CGO_ENABLED": "0",
    "GOTOOLCHAIN": "local",
    "GOPROXY": "off",
    "GOCACHE": "/tmp/go-cache",
    "GOMAXPROCS": "2",
}


# Some systemd user managers lack delegated controllers. Check the effective
# cgroup v2 files before starting bwrap. No caller input goes into shell code.
_CHECK_LIMITS = """
IFS=: read -r _ _ group < /proc/self/cgroup
cd "/sys/fs/cgroup$group"
read -r quota period < cpu.max
if ! [[ "$quota" != max && "$quota" -le $((2 * period)) &&
        $(<memory.max) == 2147483648 && $(<memory.swap.max) == 0 &&
        $(<pids.max) == 128 ]]; then
    echo 'sandbox cgroup limits unavailable' >&2
    exit 125
fi
exec "$@"
"""


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool = False
    truncated: bool = False


def _mounts(workspace: Path, grader: Path | None, extra_ro: dict[str, Path]) -> list[str]:
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError("sandbox workspace must be a directory, not a symlink")
    # fmt: off
    args = [
        "--ro-bind", "/usr/bin", "/usr/bin",
        "--ro-bind", "/usr/lib", "/usr/lib",
        "--symlink", "usr/bin", "/bin",
        "--symlink", "usr/lib", "/lib",
        "--proc", "/proc",
        "--dev", "/dev",
        "--size", str(512 * 1024**2), "--tmpfs", "/tmp",
        "--dir", "/tmp/home",
        "--bind", str(workspace.absolute()), "/work",
    ]
    # fmt: on
    if Path("/usr/lib64").is_dir():
        args.extend(["--ro-bind", "/usr/lib64", "/usr/lib64", "--symlink", "usr/lib64", "/lib64"])
    if (_GO / "bin/go").is_file():
        args.extend(["--ro-bind", str(_GO), "/opt/go"])
    if grader is not None:
        args.extend(["--ro-bind", str(grader.absolute()), "/grader"])
    # Never traverse an agent-controlled symlink when setting up a later mount.
    reserved = {"usr", "lib", "lib64", "bin", "opt", "work", "tmp", "dev", "proc", "grader"}
    for destination, source in extra_ro.items():
        path = PurePosixPath(destination)
        if (
            path.root != "/"
            or len(path.parts) < 2
            or ".." in path.parts
            or path.parts[1] in reserved
        ):
            raise ValueError(f"unsafe sandbox mount point: {destination!r}")
        args.extend(["--ro-bind", str(source.absolute()), str(path)])
    return [*args, "--remount-ro", "/"]


async def _drain(stream: asyncio.StreamReader, output: bytearray) -> bool:
    """Keep reading after the cap so a full pipe cannot stall the child."""
    truncated = False
    while chunk := await stream.read(65536):
        remaining = _OUTPUT_LIMIT - len(output)
        truncated |= len(chunk) > remaining
        output.extend(chunk[:remaining])
    return truncated


async def run(
    workspace: Path,
    command: list[str],
    *,
    timeout: float,
    grader: Path | None = None,
    extra_ro: dict[str, Path] | None = None,
    env: dict[str, str] | None = None,
) -> Result:
    """Run in /work. Missing isolation tools fail the run without a host fallback."""
    if not command or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("a command and a finite positive timeout are required")
    # Use a scope so systemd-run execs bwrap in place. The cgroup limits apply
    # to the whole tree, even if a tool forks or starts a new session.
    # fmt: off
    args = [
        "/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
        "--expand-environment=no", "--no-ask-password",
        "-p", "CPUQuota=200%", "-p", "MemoryMax=2G", "-p", "MemorySwapMax=0",
        "-p", "TasksMax=128", "-p", f"RuntimeMaxSec={math.ceil(timeout) + 2}s",
        "-p", "TimeoutStopSec=1s", "--",
        "/usr/bin/bash", "-ec", _CHECK_LIMITS, "check-limits",
        "/usr/bin/prlimit", "--core=0", "--fsize=67108864", "--nofile=1024", "--",
        "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns",
        "--assert-userns-disabled", "--cap-drop", "ALL", "--die-with-parent",
        "--new-session", "--hostname", "sandbox", "--clearenv",
        *_mounts(workspace, grader, extra_ro or {}),
    ]
    # fmt: on
    for key, value in (_ENV | (env or {})).items():
        args.extend(["--setenv", key, value])
    args.extend(["--chdir", "/work", "--", *command])
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd="/",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={"PATH": "/usr/bin", "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"},
            umask=0o077,
        )
    except OSError as exc:
        return Result(127, b"", str(exc).encode())

    assert proc.stdout is not None and proc.stderr is not None
    stdout, stderr = bytearray(), bytearray()
    done = asyncio.gather(_drain(proc.stdout, stdout), _drain(proc.stderr, stderr), proc.wait())
    timed_out = False
    try:
        await asyncio.wait_for(asyncio.shield(done), timeout)
    except TimeoutError:
        timed_out = True
    finally:
        # Killing bwrap kills the PID namespace init (--die-with-parent).
        # Reap and finish draining even on caller cancellation.
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
        out_cut, err_cut, code = await done
    return Result(code, bytes(stdout), bytes(stderr), timed_out, out_cut or err_cut)
