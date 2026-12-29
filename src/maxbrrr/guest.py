"""Fixed entry point in a private, per-job Linux checkout. No remote shell arguments."""

import json
import os
import sys
from pathlib import Path

from . import history
from .domain import digest
from .runner import LIMIT, Job, artifacts, checksum, encode, filemap, regular


def collect(root, r):
    """Prioritize original run, replay and diagnostics. Keep overflow in the guest."""
    files = {f"results/{r.id}.json": r.model_dump_json().encode()}
    optional = []
    for name in artifacts(r):
        path = root / name
        if path.resolve() != path:
            raise ValueError("linked artifact")
        if not path.exists():
            continue
        if name.endswith((".prompt", "/prompt.txt", "/application.txt", ".jpg", ".wire.json")):
            optional.append(name)
        else:
            files[name] = regular(path)
    budget = LIMIT - sum(map(len, files.values()))
    omitted = 0
    for name in sorted(optional, key=lambda n: n.endswith(".jpg")):
        path = root / name
        if path.stat().st_size > budget:
            omitted += 1
            continue
        files[name] = regular(path)
        budget -= len(files[name])
    return files, omitted


def main():
    root = Path.cwd()
    job = Job.model_validate_json(Path("job.json").read_bytes())
    if root.name != job.id or Path(__file__).resolve().parents[2] != root:
        raise ValueError("wrong guest or package")
    if sys.argv[1] == "collect":
        rid = history.valid_id(Path("allocated").read_text())
        r = history.read(root, rid)
        files, omitted = collect(root, r)
        print(
            json.dumps(
                {
                    "job": digest(job.model_dump()),
                    "omitted_gallery_files": omitted,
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
