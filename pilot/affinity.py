"""Generate a native Linux filter restricting post-placement CPU changes.

The trusted guest creates it before starting a sandbox. No candidate path
or candidate-selected syscall enters the policy. Retain the CPU quota too.
"""

import ctypes
import errno
import os
from pathlib import Path


def build_policy(folder: Path) -> None:
    lib = ctypes.CDLL("libseccomp.so.2")
    ptr, uint, num = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    lib.seccomp_init.argtypes = [uint]
    lib.seccomp_init.restype = ptr
    lib.seccomp_release.argtypes = [ptr]
    lib.seccomp_release.restype = None
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ptr, uint, num, ctypes.c_uint]
    lib.seccomp_export_bpf.argtypes = [ptr, num]
    # SCMP_ACT_ALLOW and SCMP_ACT_ERRNO(EPERM)
    ctx = lib.seccomp_init(0x7FFF0000)
    if not ctx:
        raise RuntimeError("no filter context")
    try:
        call = lib.seccomp_syscall_resolve_name(b"sched_setaffinity")
        if call < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, call, 0):
            raise RuntimeError("affinity guard unavailable")
        with (folder / "bound.bpf").open("xb") as file:
            if lib.seccomp_export_bpf(ctx, file.fileno()):
                raise RuntimeError("affinity guard export failed")
    finally:
        lib.seccomp_release(ctx)


def bounded(command: list[str]) -> list[str]:
    return [
        "/usr/bin/setpriv",
        "--no-new-privs",
        "--seccomp-filter",
        "/policy/bound.bpf",
        "--",
        *command,
    ]


def capacity():
    import shutil

    memory = next(
        int(line.split()[1]) * 1024
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )
    free = shutil.disk_usage(".").free
    cores = len(os.sched_getaffinity(0))
    if not set(range(8)).issubset(os.sched_getaffinity(0)):
        raise RuntimeError("need guest CPUs 0 through 7")
    prefix = Path("/sys/fs/cgroup")
    group = Path("/proc/self/cgroup").read_text().strip()
    if not group.startswith("0::/"):
        raise RuntimeError("cgroup v2 required")
    current = prefix / group[4:]
    while current != prefix:
        quota, period = (current / "cpu.max").read_text().split()
        if quota != "max":
            cores = min(cores, int(quota) // int(period))
        limit = (current / "memory.max").read_text().strip()
        if limit != "max":
            memory = min(memory, int(limit) - int((current / "memory.current").read_text()))
        current = current.parent
    if cores < 8 or memory < 13 * (1 << 30) or free < 9 * (1 << 30):
        raise RuntimeError("insufficient effective resources")
    return {"cores": cores, "available_mib": memory >> 20, "storage_mib": free >> 20}
