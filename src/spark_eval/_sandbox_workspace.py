"""Trusted supervisor outside bwrap, inside the private mount namespace.

Run only via sandbox.run with an isolated Python interpreter. The mounted
scratch tree has no writers during transfer. Neither the host workspace nor
the supervisor's Python environment is mounted in the command sandbox.
"""

import os
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


def _copy(source: Path, destination: Path, budget: int, depth: int = 0) -> int:
    # tmpfs limits allocated pages, so bound logical bytes too (sparse files).
    if depth > 32:
        raise ValueError("directory depth")
    with os.scandir(source) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            target = destination / entry.name
            if stat.S_ISDIR(info.st_mode):
                target.mkdir(mode=0o700)
                budget = _copy(Path(entry.path), target, budget, depth + 1)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= budget:
                budget -= info.st_size
                shutil.copyfile(entry.path, target)
                target.chmod(0o600 | (info.st_mode & stat.S_IXUSR))
            else:
                raise ValueError("unsafe or oversized file")
    return budget


def main() -> int:
    _, source, mount, size, inodes, mode, *command = sys.argv
    workspace, scratch = Path(source), Path(mount)
    limits = os.statvfs(scratch)
    if (
        not scratch.is_mount()
        or limits.f_blocks * limits.f_frsize != int(size)
        or limits.f_files != int(inodes)
    ):
        raise ValueError("unbounded scratch mount")
    _copy(workspace, scratch, int(size))
    child = subprocess.Popen(command)

    def stop(signum, frame):
        child.kill()

    signal.signal(signal.SIGTERM, stop)
    code = child.wait()
    if mode == "export":
        # After SIGKILL, the PID namespace may still be shutting down.
        # The supervisor is the only remaining task allowed in this scope.
        for _ in range(100):
            if Path("pids.current").read_text().strip() == "1":
                break
            time.sleep(0.005)
        else:
            raise ValueError("sandbox still active")
        with TemporaryDirectory(dir=workspace.parent) as output:
            _copy(scratch, Path(output), int(size))
            # Atomic exchange keeps the original intact even on interruption.
            subprocess.run(
                ["/usr/bin/mv", "--exchange", "--no-copy", "-T", output, workspace], check=True
            )
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError):
        print("sandbox workspace transfer failed", file=sys.stderr)
        sys.exit(125)
