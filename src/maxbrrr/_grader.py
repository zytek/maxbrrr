"""Client copied into /grader. Only the verifier can request isolated executions."""

import json
import socket
from base64 import b64decode, b64encode


def run(files: dict[str, bytes], *command: str, stdin: bytes = b"") -> tuple[int, bytes]:
    request = json.dumps(
        {
            "files": {k: b64encode(v).decode() for k, v in files.items()},
            "command": command,
            "stdin": b64encode(stdin).decode(),
        }
    ).encode()
    with socket.socket(socket.AF_UNIX) as s:
        s.connect("/jobs/socket")
        s.sendall(len(request).to_bytes(4, "big") + request)
        with s.makefile("rb") as stream:
            code, data = json.load(stream)
    return code, b64decode(data)


def report(**checks: bool):
    print(json.dumps({"checks": checks}))
    raise SystemExit(0 if all(checks.values()) else 1)
