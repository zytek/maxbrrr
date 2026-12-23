import asyncio
import socket

import pytest

from spark_eval import sandbox


async def test_workspace_is_the_only_persistent_writable_mount(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    hidden = tmp_path / "private"
    hidden.write_text("hidden tests")
    monkeypatch.setenv("HOST_SECRET", "must not leak")
    result = await sandbox.run(
        work,
        [
            "bash",
            "-ec",
            """
            test "$PWD" = /work
            test -z "$HOST_SECRET"
            test ! -e /grader
            test ! -e /home
            test ! -e /etc
            ln -s "$1" link
            test ! -e link
            rm link
            test ! -w /usr/bin
            test ! -w /
            test "$EXPLICIT" = '$HOME'
            touch "$HOME"/file /tmp/file saved
            echo output
            echo error >&2
            exit 42
            """,
            "test",
            str(hidden),
        ],
        env={"EXPLICIT": "$HOME"},
        timeout=5,
    )
    assert result == sandbox.Result(42, b"output\n", b"error\n")
    assert (work / "saved").is_file()
    assert hidden.read_text() == "hidden tests"
    result = await sandbox.run(
        work,
        ["bash", "-ec", 'test -f saved && test ! -e /tmp/file && test ! -e "$HOME/file"'],
        timeout=5,
    )
    assert result.returncode == 0, result.stderr


async def test_no_host_network_even_on_loopback(tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        script = """
import socket, sys
addr = ("127.0.0.1", int(sys.argv[1]))
s = socket.socket()
s.settimeout(1)
assert s.connect_ex(addr) != 0
# Pi and its relay still need loopback in their private namespace.
with socket.socket() as relay:
    relay.bind(addr)
    relay.listen()
    socket.create_connection(addr, timeout=1).close()
"""
        result = await sandbox.run(tmp_path, ["python3", "-c", script, str(port)], timeout=5)
        assert result.returncode == 0, result.stderr


async def test_explicit_read_only_mounts_and_unix_socket(tmp_path):
    work, grader, bridge = (tmp_path / name for name in ("work", "grader", "bridge"))
    for directory in (work, grader, bridge):
        directory.mkdir()
    (grader / "check.py").write_text("""
import socket
from pathlib import Path
assert Path('/bridge').is_dir()
with socket.socket(socket.AF_UNIX) as s:
    s.connect('/bridge/relay')
    s.sendall(b'hello')
""")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(bridge / "relay"))
        listener.listen()
        result = await sandbox.run(
            work,
            [
                "bash",
                "-ec",
                "test ! -w /grader/check.py; test ! -w /bridge; python3 /grader/check.py",
            ],
            timeout=5,
            grader=grader,
            extra_ro={"/bridge": bridge},
        )
        assert result.returncode == 0, result.stderr
        listener.settimeout(1)
        with listener.accept()[0] as stream:
            assert stream.recv(5) == b"hello"


async def test_fail_closed_on_mount_error(tmp_path):
    result = await sandbox.run(
        tmp_path, ["touch", "marker"], timeout=5, grader=tmp_path / "missing"
    )
    assert result.returncode != 0
    assert not (tmp_path / "marker").exists()
    with pytest.raises(ValueError):
        await sandbox.run(tmp_path, ["true"], timeout=5, extra_ro={"/work/x": tmp_path})


async def test_caps_both_streams_without_blocking(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "_OUTPUT_LIMIT", 128)
    result = await sandbox.run(
        tmp_path,
        ["python3", "-c", "import sys; print('a'*500000); print('b'*500000,file=sys.stderr)"],
        timeout=5,
    )
    assert result == sandbox.Result(0, b"a" * 128, b"b" * 128, truncated=True)


@pytest.mark.parametrize("cancel", [True, False])
async def test_terminates_detached_descendants(tmp_path, cancel):
    script = """
import os, subprocess, sys
subprocess.Popen([sys.executable, "-c",
    "import time; time.sleep(0.7); open('leak', 'w').close()"], start_new_session=True)
print("started", flush=True)
open("ready", "w").close()
os.wait()
"""
    task = asyncio.create_task(
        sandbox.run(tmp_path, ["python3", "-c", script], timeout=5 if cancel else 0.5)
    )
    if cancel:
        await asyncio.sleep(0.5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        result = await task
        assert result.timed_out and result.returncode != 0
        assert result.stdout == b"started\n"
    # The supervisor exports only after the cgroup has no surviving child.
    assert (tmp_path / "ready").exists()
    assert not (tmp_path / "leak").exists()


async def test_resource_limits_and_no_privileges(tmp_path):
    result = await sandbox.run(
        tmp_path,
        [
            "python3",
            "-c",
            """
import resource
from pathlib import Path
assert resource.getrlimit(resource.RLIMIT_NOFILE) == (1024, 1024)
assert resource.getrlimit(resource.RLIMIT_FSIZE) == (67108864, 67108864)
status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
assert int(status["NoNewPrivs"]) == 1
assert int(status["CapBnd"], 16) == 0
""",
        ],
        timeout=5,
    )
    assert result.returncode == 0, result.stderr


async def test_hidden_session_transfer_and_discard(tmp_path):
    result = await sandbox.run(
        tmp_path,
        ["bash", "-ec", "mkdir .sessions; echo saved >.sessions/f; chmod +x .sessions/f"],
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    result = await sandbox.run(
        tmp_path,
        ["bash", "-ec", "test -x .sessions/f; cat .sessions/f; rm -r .sessions"],
        timeout=5,
        discard=True,
    )
    assert result.returncode == 0 and result.stdout == b"saved\n"
    assert (tmp_path / ".sessions/f").read_text() == "saved\n"


async def test_aggregate_work_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "_WORK_BYTES", 65536)
    monkeypatch.setattr(sandbox, "_WORK_INODES", 10)
    script = """
import errno, os
from pathlib import Path
assert os.statvfs(".").f_files == 10
Path("page").write_bytes(b"x" * 65536)
try:
    Path("full").write_bytes(b"x")
except OSError as e:
    assert e.errno == errno.ENOSPC
else:
    raise AssertionError("exceeded byte limit")
for n in range(7):
    Path(str(n)).touch()
try:
    Path("extra").touch()
except OSError as e:
    assert e.errno == errno.ENOSPC
else:
    raise AssertionError("exceeded inode limit")
"""
    result = await sandbox.run(tmp_path, ["python3", "-c", script], timeout=5)
    assert result.returncode == 0, result.stderr
    assert len(list(tmp_path.iterdir())) == 9


@pytest.mark.parametrize(
    "operation",
    [
        "ln -s /etc/passwd link",
        "mkfifo fifo",
        "ln file link",
        "truncate -s 48M large; truncate -s 48M huge",
    ],
)
async def test_reject_unsafe_export_without_losing_input(tmp_path, operation):
    (tmp_path / "file").write_text("original")
    result = await sandbox.run(
        tmp_path,
        ["bash", "-ec", "echo modified >file; " + operation],
        timeout=5,
    )
    assert result.returncode == 125 and b"workspace transfer failed" in result.stderr
    assert list(tmp_path.iterdir()) == [tmp_path / "file"]
    assert (tmp_path / "file").read_text() == "original"


async def test_invalid_input_never_reaches_command(tmp_path):
    (tmp_path / "link").symlink_to("/etc/passwd")
    result = await sandbox.run(tmp_path, ["echo", "started"], timeout=5)
    assert result.returncode == 125 and not result.stdout
