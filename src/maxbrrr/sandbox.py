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
from tempfile import TemporaryDirectory

_OUTPUT_LIMIT = 4 * 1024 * 1024  # per stream
_WORK_BYTES = 64 * 1024**2
_WORK_INODES = 4096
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
/usr/bin/mount -in -t tmpfs -o "$1" tmpfs "$2"
shift 2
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
    discard: bool = False,
    lane: int | None = None,
) -> Result:
    """Run in a bounded copy of the workspace or fail closed.

    Graders and discard runs never export. Other runs replace the supplied
    directory with its regular files and directories, including on failure
    when possible. Invalid transfers retain the original and fail the run.
    """
    if not command or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("a command and a finite positive timeout are required")
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError("sandbox workspace must be a directory, not a symlink")
    if lane is not None and (type(lane) is not int or not 0 <= lane < 8):
        raise ValueError("invalid pilot lane")
    limits = _CHECK_LIMITS
    cpu, memory = "200%", "2G"
    if lane is not None:
        cpu, memory = "100%", "1536M"
        limits = limits.replace('"$quota" -le $((2 * period))', '"$quota" -eq "$period"').replace(
            "2147483648", "1610612736"
        )
    mode = "discard" if discard or grader is not None else "export"
    helper = Path(__file__).with_name("_sandbox_workspace.py").absolute()
    options = f"size={_WORK_BYTES},nr_inodes={_WORK_INODES},mode=0700,nosuid,nodev"
    # Mount only in a private namespace, then drop mount capabilities before
    # running the supervisor. Never give bwrap a writable host directory.
    with TemporaryDirectory(dir="/tmp") as scratch:
        # fmt: off
        args = [
            "/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
            "--expand-environment=no", "--no-ask-password",
            "-p", f"CPUQuota={cpu}", "-p", f"MemoryMax={memory}", "-p", "MemorySwapMax=0",
            "-p", "TasksMax=128", "-p", f"RuntimeMaxSec={math.ceil(timeout) + 2}s",
            "-p", "TimeoutStopSec=1s", "--",
            "/usr/bin/unshare", "--map-current-user", "--mount", "--keep-caps",
            *(["/usr/bin/taskset", "-c", str(lane)] if lane is not None else []),
            "/usr/bin/bash", "-ec", limits, "check-limits", options, scratch,
            "/usr/bin/setpriv", "--ambient-caps=-all", "--inh-caps=-all",
            "/usr/bin/python3", "-IS", str(helper), str(workspace.absolute()), scratch,
            str(_WORK_BYTES), str(_WORK_INODES), mode,
            "/usr/bin/prlimit", "--core=0", "--fsize=67108864", "--nofile=1024", "--",
            "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns",
            "--assert-userns-disabled", "--cap-drop", "ALL", "--die-with-parent",
            "--new-session", "--hostname", "sandbox", "--clearenv",
            *_mounts(Path(scratch), grader, extra_ro or {}),
        ]
        # fmt: on
        for key, value in (_ENV | (env or {})).items():
            args.extend(["--setenv", key, value])
        args.extend(["--chdir", "/work", "--", *command])
        return await _execute(args, timeout)


async def _execute(args: list[str], timeout: float) -> Result:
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
        # SIGTERM lets the supervisor kill bwrap, reap and export partial
        # work. A stuck supervisor gets a hard stop, including on cancellation.
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.terminate()
            try:
                await asyncio.wait_for(asyncio.shield(done), 1.5)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    proc.kill()
        out_cut, err_cut, code = await done
    return Result(code, bytes(stdout), bytes(stderr), timed_out, out_cut or err_cut)
