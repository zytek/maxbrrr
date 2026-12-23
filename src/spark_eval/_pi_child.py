"""Entrypoint run by the sandbox's isolated Python, with no host credentials."""

import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class Relay(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        size = int(self.headers["Content-Length"])
        with socket.socket(socket.AF_UNIX) as upstream:
            upstream.connect("/control/socket")
            upstream.sendall(size.to_bytes(4, "big") + self.rfile.read(size))
            with upstream.makefile("rb", buffering=0) as response:
                shutil.copyfileobj(response, self.wfile)


def main():
    with HTTPServer(("127.0.0.1", 0), Relay) as relay:
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        config = Path("/tmp/agent")
        config.mkdir()
        provider = json.loads(Path("/control/provider").read_text())
        provider["baseUrl"] = f"http://127.0.0.1:{relay.server_port}/v1"
        (config / "models.json").write_text(json.dumps({"providers": {"spark": provider}}))
        settings = {
            "cacheWarming": "off",
            "retry": {"enabled": False, "provider": {"maxRetries": 0}},
            "compaction": {"reserveTokens": provider["models"][0]["maxTokens"]},
        }
        (config / "settings.json").write_text(json.dumps(settings))
        with (
            Path("/control/prompt").open() as prompt,
            subprocess.Popen(sys.argv[1:], stdin=prompt, stdout=subprocess.PIPE) as pi,
        ):
            assert pi.stdout
            for line in pi.stdout:
                # The sandbox and parent share CLOCK_MONOTONIC.
                sys.stdout.buffer.write(str(time.monotonic_ns()).encode() + b"\t" + line)
                sys.stdout.buffer.flush()
            return pi.wait()


if __name__ == "__main__":
    sys.exit(main())
