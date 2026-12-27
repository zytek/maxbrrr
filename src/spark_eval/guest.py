"""Fixed entry point in a private, per-job Linux checkout. No remote shell arguments."""

import json
import os
import sys
from pathlib import Path

from . import history
from .domain import digest
from .runner import Job, artifacts, checksum, encode, filemap, regular


def main():
    root = Path.cwd()
    job = Job.model_validate_json(Path("job.json").read_bytes())
    if root.name != job.id or Path(__file__).resolve().parents[2] != root:
        raise ValueError("wrong guest or package")
    if sys.argv[1] == "collect":
        rid = history.valid_id(Path("allocated").read_text())
        r = history.read(root, rid)
        files = {f"results/{rid}.json": r.model_dump_json().encode()}
        for name in artifacts(r):
            path = root / name
            if path.resolve() != path:
                raise ValueError("linked artifact")
            if path.exists():
                files[name] = regular(path)
        print(
            json.dumps(
                {
                    "job": digest(job.model_dump()),
                    "id": rid,
                    "files": json.loads(encode(files)),
                    "sha": checksum(files),
                }
            )
        )
        return
    if sys.argv[1] != "run":
        raise ValueError
    os.umask(0o077)
    Path("started").touch(exist_ok=False)
    history.atomic(Path("state"), "running")
    code = 2
    try:
        from . import cli, config

        if checksum(filemap(root)) != job.source:
            raise ValueError("source changed")
        _, p = config.load_profile(root, job.profile, None, None)
        if (
            p.url not in (job.endpoint.url, f"http://127.0.0.1:{job.endpoint.port}/v1")
            or p.model not in job.endpoint.models
        ):
            raise ValueError("endpoint changed")
        with Path("output").open("w") as log:
            sys.stdout = sys.stderr = log
            try:
                cli.dispatch(
                    root,
                    job.profile,
                    None,
                    None,
                    Path("evidence.toml") if job.attested else None,
                    server_spec=Path("spec.json") if job.spec else None,
                    guest_job=job,
                    **job.model_dump(
                        exclude={
                            "id",
                            "version",
                            "controller",
                            "source",
                            "revision",
                            "profile",
                            "endpoint",
                            "target",
                            "spec",
                            "attested",
                            "pair_entropy",
                        }
                    ),
                )
                code = 0
            except cli.typer.Exit as e:
                code = e.exit_code
            except KeyboardInterrupt:
                code = 1
    finally:
        history.atomic(Path("state"), f"exit {code}")


if __name__ == "__main__":
    main()
