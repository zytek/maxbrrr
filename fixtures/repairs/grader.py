"""Small test driver used inside the independent grading sandbox."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile


def run(files: dict[str, bytes], *command: str, stdin: bytes = b"") -> tuple[int, bytes]:
    """Recreate inputs for each check. Never forward candidate output as a verdict."""
    with TemporaryDirectory() as work, TemporaryFile() as output:
        for name, data in files.items():
            (Path(work) / name).write_bytes(data)
        result = subprocess.run(
            command,
            cwd=work,
            input=stdin,
            stdout=output,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        # The sandbox limits file size. Bound the verifier's own memory as well.
        output.seek(0)
        data = output.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            return -1, b""
        return result.returncode, data


def report(**checks: bool) -> None:
    print(json.dumps({"checks": checks}))
    raise SystemExit(0 if all(checks.values()) else 1)
