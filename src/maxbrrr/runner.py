"""Lima controller. Only the guest sends timed requests. Engines are operator managed."""

import base64
import hashlib
import ipaddress
import json
import os
import platform
import re
import shlex
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Literal

import typer
from pydantic import Field, field_validator

from . import app_cases, config, history, inventory, quality_budget, replay, research
from .domain import WIDTH_PROTOCOLS, Label, Record, Run, digest, identifier

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
PROJECT = Path(__file__).resolve().parents[2]
OPS = PROJECT / "ops/lima"
VM = "maxbrrr"
LIMIT = 128 * 1024**2


class Target(Record):
    address: str
    port: int = Field(ge=1, le=65535)
    models: list[Label] = Field(min_length=1)

    @field_validator("address")
    @classmethod
    def lan(cls, v):
        ip = ipaddress.IPv4Address(v)
        if not any(
            ip in ipaddress.ip_network(block)
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ):
            raise ValueError("use a literal LAN endpoint")
        return str(ip)

    @property
    def url(self):
        return f"http://{self.address}:{self.port}/v1"


class Job(Record):
    version: Literal[1] = 1
    id: Label
    target: Label
    endpoint: Target
    revision: Label
    controller: Label
    source: str
    profile: Label
    suite: Label | None = None
    task: Label | None = None
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    unseeded: bool = False
    # Keep the canonical digest of existing single-job manifests for recovery.
    pair_entropy: str | None = Field(
        default=None, pattern=r"^[a-f0-9]{64}$", repr=False, exclude_if=lambda value: value is None
    )
    timeout: float = Field(default=90, gt=0, le=7200)
    change: Label | None = None
    parent: Label | None = None
    inputs: Label | None = None
    trials: int | None = Field(default=None, ge=1, le=20)
    seconds: int | None = Field(default=None, ge=1, le=86400)
    telemetry: bool = False
    smoke: bool = False
    unified: bool = Field(default=False, exclude_if=lambda value: not value)
    limit: int = 8192
    pi_app_limit: Literal[16384, 32768] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    thinking_budget: int | None = Field(
        default=None, gt=0, lt=131072, exclude_if=lambda value: value is None
    )
    sizes: str | None = None
    concurrency: Literal[1, 2, 3, 4, 8] = 1
    compact_at: int | None = None
    padding: int = 0
    harness: Label = "stock"
    spec: bool = False
    attested: bool = False


def ssh(command: str, *, data: bytes = b"", timeout=60):
    return subprocess.run(
        [
            "ssh",
            "-F",
            str(Path.home() / ".lima" / VM / "ssh.config"),
            "-o",
            "ControlPath=none",
            "-o",
            "BatchMode=yes",
            "-o",
            "ForwardAgent=no",
            "-o",
            "ConnectTimeout=8",
            "-l",
            "benchmark",
            "lima-" + VM,
            command,
        ],
        input=data,
        capture_output=True,
        timeout=timeout,
        check=True,
    ).stdout


def remote(script, *args, data=b"", timeout=60):
    return ssh(shlex.join(["python3", "-I", "-c", script, *args]), data=data, timeout=timeout)


def filemap(project: Path, *, qualification=False):
    """No checkout history, private inputs, dependencies or controller settings."""
    files = {}
    for folder in ("src/maxbrrr", "fixtures", "ops/lima", *(["tests"] if qualification else [])):
        if (project / folder).resolve() != project.resolve() / folder:
            raise ValueError("linked staging root")
        for path in sorted((project / folder).rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.is_symlink():
                raise ValueError("unsafe input")
            if path.is_file():
                files[path.relative_to(project).as_posix()] = path.read_bytes()
    for name in ("pyproject.toml", "uv.lock"):
        files[name] = regular(project / name)
    return files


def regular(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("missing or unsafe staging input")
    return path.read_bytes()


def checksum(files):
    return digest({n: hashlib.sha256(v).hexdigest() for n, v in files.items()})


def encode(files):
    if sum(map(len, files.values())) > LIMIT or len({n.casefold() for n in files}) != len(files):
        raise ValueError("oversized or colliding input")
    return json.dumps({n: base64.b64encode(v).decode() for n, v in files.items()}).encode()


_STAGE = """
import sys,os,json,hashlib,base64,pathlib
os.umask(0o077)
dest=pathlib.Path.home()/'jobs'/sys.argv[1]
dest.mkdir(parents=True,exist_ok=False)
files=json.load(sys.stdin)
hashes={}
for name,encoded in files.items():
    path=pathlib.Path(name)
    if path.is_absolute() or '..' in path.parts or str(path)!=name: raise ValueError()
    data=base64.b64decode(encoded,validate=True)
    file=dest/path
    file.parent.mkdir(parents=True,exist_ok=True)
    with file.open('xb') as f: f.write(data)
    if name!='job.json':hashes[name]=hashlib.sha256(file.read_bytes()).hexdigest()
if hashlib.sha256(json.dumps(hashes,sort_keys=True,separators=(',',':')).encode()).hexdigest()!=sys.argv[2]:
    raise ValueError()
"""


def stage(job_id, files):
    history.valid_id(job_id)
    remote(
        _STAGE,
        job_id,
        checksum({n: b for n, b in files.items() if n != "job.json"}),
        data=encode(files),
    )
    prefix = f"cd jobs/{job_id} && "
    ssh(prefix + "uv sync --frozen --offline", timeout=180)
    return prefix


def jobdir(root: Path, id: str):
    if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{12}", id):
        raise ValueError("invalid job")
    return root / ".local" / "runner" / id


def state(root, id):
    path = jobdir(root, id)
    if not (path / "job.json").exists():
        raise ValueError("unknown job")
    return (
        ssh(
            f"cd jobs/{id} || exit 1; "
            f"if systemctl --user is-active --quiet maxbrrr-{id}.service; then cat state; "
            'else case "$(cat state)" in "exit "*) cat state;; *) echo lost;; esac; fi'
        )
        .decode()
        .strip()
    )


def put(root: Path, name: str, data: bytes, *, check_only=False):
    path = root / name
    if (
        not path.is_relative_to(root)
        or ".." in path.parts
        or any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root))
    ):
        raise ValueError("unsafe output")
    if path.exists():
        if regular(path) != data:
            raise ValueError("existing file differs")
        return
    if check_only:
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    import tempfile

    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    try:
        os.link(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def artifacts(r: Run):
    rid = history.valid_id(r.id)
    yield f".local/replay/{rid}.json"
    for a in r.attempts:
        key = history.valid_id(a.key)
        if r.protocol in WIDTH_PROTOCOLS:
            for name in ("first.wire.json", "last.wire.json", "turns.json"):
                yield f".local/tasks/{rid}/{key}/{name}"
        if r.protocol == "sessions-v1":
            yield f".local/tasks/{rid}/{a.case}.trace"
        elif r.settings.get("grader") in app_cases.GRADERS:
            for name in (
                "prompt.txt",
                "answer.txt",
                "trace.bin",
                "application.txt",
                "grader.log",
                "before.jpg",
                "after.jpg",
            ):
                yield f".local/tasks/{rid}/{key}/{name}"
        elif r.settings.get("timing") == "pi-json-v1":
            names = (
                ("trace", "answer.txt", "prompt.txt", "jobs.py", "grader.log")
                if r.protocol == "journey-v1"
                else ("trace.bin", "answer.txt", "prompt.txt", "changes.patch", "grader.log")
            )
            for name in names:
                yield f".local/tasks/{rid}/{key}/{name}"
        elif r.protocol.startswith(("single-", "context-curve")):
            yield f".local/answers/{rid}/{key}.txt"
            yield f".local/answers/{rid}/{key}.prompt"


def publish(root: Path, job: Job, raw: bytes):
    if len(raw) > 2 * LIMIT:
        raise ValueError("oversize")
    bundle = json.loads(raw)
    if bundle["job"] != digest(job.model_dump()):
        raise ValueError("different job")
    files = {n: base64.b64decode(b, validate=True) for n, b in bundle["files"].items()}
    if checksum(files) != bundle["sha"] or len({n.casefold() for n in files}) != len(files):
        raise ValueError("collection digest mismatch")
    rid = history.valid_id(bundle["id"])
    result = f"results/{rid}.json"
    r = Run.model_validate_json(files.pop(result))
    if (
        r.id != rid
        or not job.suite
        or r.protocol != job.suite + "-v1"
        or r.profile != job.profile
        or r.model not in job.endpoint.models
        or r.evaluator != job.revision
        or r.settings.get("snapshot") != job.source
        or not r.ended
    ):
        raise ValueError("unexpected guest result")
    recipe = files[f".local/replay/{rid}.json"]
    bundle_input = replay.Bundle.model_validate_json(recipe)
    if recipe != bundle_input.model_dump_json().encode() or digest(
        bundle_input.model_dump()
    ) != r.evidence.get("input_digest"):
        raise ValueError("altered replay payload")
    if not files.keys() <= set(artifacts(r)):
        raise ValueError("unexpected guest artifact")
    files[f"reports/{rid}.md"] = history.report(r).encode()
    files[result] = r.model_dump_json(indent=2).encode()
    for n, b in files.items():
        put(root, n, b, check_only=True)
    for n, b in files.items():
        put(root, n, b)
    if bundle.get("omitted_gallery_files"):
        typer.echo(
            "Gallery transfer limit reached. Some private artifacts remain in the guest.", err=True
        )
    return rid


def collect_job(root, id):
    path = jobdir(root, id)
    job = Job.model_validate_json((path / "job.json").read_bytes())
    if job.id != id:
        raise ValueError
    raw = ssh(f"cd jobs/{id} && .venv/bin/python -m maxbrrr.guest collect", timeout=240)
    prior = path / "allocated"
    allocated = history.valid_id(json.loads(raw)["id"])
    if prior.exists() and prior.read_text() != allocated:
        raise ValueError("unexpected run allocation")
    rid = publish(root, job, raw)
    if not prior.exists():
        history.atomic(prior, rid, create=True)
    history.atomic(path / "collected", rid)
    typer.echo(f"Collected {rid}")
    return rid


def prepare_job(
    root: Path, profile: str, target: str, *, suite=None, server_spec=None, evidence=None, **kwargs
):
    if os.getenv("MAXBRRR_API_KEY"):
        raise ValueError("LAN targets must not use a controller credential")
    path = root / ".local/targets.toml"
    endpoint = Target.model_validate(tomllib.loads(path.read_text())[history.valid_id(target)])
    _, p = config.load_profile(root, profile, None, None)
    if kwargs.get("unified"):
        kwargs.update(timeout=quality_budget.TIMEOUT, limit=quality_budget.OUTPUT)
    if p.model not in endpoint.models or p.url not in (
        endpoint.url,
        f"http://127.0.0.1:{endpoint.port}/v1",
    ):
        raise ValueError("profile must match selected LAN target")
    if suite and not kwargs.get("smoke") and (not p.review or not evidence):
        raise replay.ReplayError(
            "Scored Lima runs require review and launch evidence. Use --smoke for validation."
        )
    files = filemap(PROJECT)
    source = checksum(files)
    if suite in ("repository", "repository-hard", "width-repository") or (
        suite == "task" and str(kwargs.get("task")).startswith("repo-py-")
    ):
        from . import repository

        files[repository.ARCHIVE] = repository.snapshot_archive()
    files[f"profiles/{profile}.toml"] = regular(root / f"profiles/{profile}.toml")
    if p.review:
        research.read(root, p)
        name = f"research/{p.review}.toml"
        files[name] = regular(root / name)
    if server_spec:
        inventory.attach({}, endpoint.url, server_spec)
        files["spec.json"] = regular(server_spec)
    if evidence:
        wrapper = tomllib.loads(regular(evidence).decode())
        if Path(wrapper["source"]).name != wrapper["source"]:
            raise ValueError("launch evidence must be a sibling file")
        data = regular(evidence.parent / wrapper["source"])
        facts = json.loads(data)
        if (
            not isinstance(facts, dict)
            or hashlib.sha256(data).hexdigest() != wrapper["source_sha256"]
            or any(
                facts.get(k) != v
                for k, v in (("engine", p.engine), ("model", p.model), ("url", endpoint.url))
            )
        ):
            raise ValueError("runtime evidence identity mismatch")
        if kwargs.get("unified"):
            recipe = facts.get("recipe")
            quality_budget.require_dry_off(
                p.engine,
                p.model,
                recipe.get("dry_multiplier") if isinstance(recipe, dict) else None,
            )
        files["evidence.json"] = data
        files["evidence.toml"] = (
            'source="evidence.json"\nsource_sha256=' + json.dumps(wrapper["source_sha256"])
        ).encode()
    for key in ("inputs", "parent"):
        rid = kwargs.get(key)
        if rid:
            name = f"results/{history.valid_id(rid)}.json"
            original = history.read(root, rid)
            files[name] = original.model_dump_json().encode()
            if key == "inputs":
                name = f".local/replay/{rid}.json"
                files[name] = replay.load(root, original).model_dump_json().encode()
    job = Job(
        id=identifier(),
        target=target,
        endpoint=endpoint,
        revision=config.revision(),
        controller=platform.system() + "-" + platform.machine(),
        source=source,
        profile=profile,
        suite=suite,
        spec=bool(server_spec),
        attested=bool(evidence),
        **kwargs,
    )
    if job.task and job.task.startswith("private-"):
        raise ValueError("private transfer disabled")
    return job, files


def stage_job(root: Path, job: Job, files: dict[str, bytes]):
    dest = jobdir(root, job.id)
    history.atomic(dest / "job.json", job.model_dump_json(), create=True)
    typer.echo(f"Lima job {job.id}")
    files["job.json"] = job.model_dump_json().encode()
    prefix = stage(job.id, files)
    if job.suite and not job.smoke:
        width = 2 if job.suite == "stability" else job.concurrency
        checked = qualification(prefix, width, quick=True)
        require_qualification(root, job.source, checked, width)
    return prefix


def execute_job(root: Path, job: Job, prefix: str, *, stop=None):
    dest = jobdir(root, job.id)
    suite = job.suite
    ssh(
        prefix
        + f"echo staged >state && systemd-run --user --quiet --collect --unit=maxbrrr-{job.id} "
        '--property=RuntimeMaxSec=172800 --working-directory="$PWD" '
        '"$PWD/.venv/bin/python" -m maxbrrr.guest run'
    )
    while True:
        if suite and not (dest / "allocated").exists():
            allocated = (
                ssh(prefix + "if test -f allocated; then cat allocated; fi").decode().strip()
            )
            if allocated:
                history.atomic(dest / "allocated", history.valid_id(allocated), create=True)
        status = state(root, job.id)
        if status.startswith("exit "):
            break
        if status == "lost":
            raise replay.ReplayError(
                "Guest job ended without a final status. Inspect the guest before retrying."
            )
        if status not in ("staged", "running"):
            raise ValueError("unrecognized state")
        if stop is None:
            time.sleep(2)
        elif stop.wait(2):
            raise replay.ReplayError("Controller detached. Use runner status before retrying.")
    code = int(status.split()[1])
    if not suite or (code == 2 and not job.pair_entropy):
        typer.echo(ssh(prefix + "test ! -f output || tail -c 8192 output").decode(errors="replace"))
    if suite and ssh(prefix + "test -f allocated && echo yes || true").strip() == b"yes":
        collect_job(root, job.id)
    elif suite and not code:
        raise ValueError("missing allocation")
    return code


def launch(root: Path, profile: str, target: str, **kwargs):
    job, files = prepare_job(root, profile, target, **kwargs)
    return execute_job(root, job, stage_job(root, job, files))


@app.command()
def status(ctx: typer.Context, id: str | None = None):
    if id:
        typer.echo(state(ctx.obj, id))
    else:
        subprocess.run(["limactl", "list", VM], check=True)


@app.command()
def collect(ctx: typer.Context, id: str):
    collect_job(ctx.obj, id)


@app.command()
def cancel(ctx: typer.Context, id: str):
    if state(ctx.obj, id) in ("staged", "running"):
        ssh(f"systemctl --user kill --kill-whom=main --signal=INT maxbrrr-{id}.service")


def qualification(prefix: str, width: int, *, quick: bool):
    if width not in (1, 2, 3, 4):
        raise replay.ReplayError("Lima supports one to four workers.")
    raw = ssh(
        prefix
        + f"uv run --offline --frozen python ops/lima/doctor.py --width {width} "
        + ("--quick" if quick else "")
        + " || cat /dev/null",
        timeout=600,
    )
    report = json.loads(raw)
    if report["width"] != width or report["quick"] is not quick or report["ok"] is not True:
        typer.echo(raw.decode(errors="replace")[-3000:], err=True)
        raise replay.ReplayError("Guest qualification failed.")
    return report


def require_qualification(root, source, checked, width):
    path = root / ".local/runner" / f"doctor-{width}.json"
    if path.is_file():
        record = json.loads(regular(path))
        prior = record["report"]
        if (
            record["source"] == source
            and prior["width"] == width
            and prior["ok"] is True
            and prior["quick"] is False
            and prior["checks"]["identity"] == checked["checks"]["identity"]
        ):
            return
    raise replay.ReplayError(f"Qualify this guest and checkout with runner doctor --width {width}.")


@app.command()
def doctor(ctx: typer.Context, width: int = 1):
    """Run offline sandbox qualification in an already provisioned guest."""
    try:
        files = filemap(PROJECT, qualification=True)
        source = checksum({n: b for n, b in files.items() if not n.startswith("tests/")})
        report = qualification(stage(identifier(), files), width, quick=False)
        history.atomic(
            ctx.obj / ".local/runner" / f"doctor-{width}.json",
            json.dumps({"source": source, "report": report}, indent=2),
        )
        typer.echo(f"Qualified {VM} at width {width}, snapshot {source}.")
    except replay.ReplayError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        typer.echo("Guest unavailable or qualification failed. Check provisioning.", err=True)
        raise typer.Exit(2) from None


@app.command()
def create():
    """Create and start a fresh plain VM. Complete one-time provisioning in docs/guest.md."""
    if (Path.home() / ".lima" / VM).exists():
        typer.echo("Guest already exists. Inspect it with runner status.", err=True)
        raise typer.Exit(2)
    recipe = str(OPS / "runner.yaml")
    subprocess.run(["limactl", "template", "validate", recipe], check=True)
    subprocess.run(["limactl", "create", "-y", "--name", VM, recipe], check=True)
    start()
    typer.echo("Now provision the new guest once using docs/guest.md before runner doctor.")


@app.command()
def start():
    subprocess.run(["limactl", "start", "-y", VM], check=True)


@app.command()
def stop():
    subprocess.run(["limactl", "stop", VM], check=True)
