"""Admit a private repair only after independently grading both pinned snapshots."""

import asyncio
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import typer
from pydantic import Field

from . import history, tasks
from .domain import Attempt, Label, Record


class Recipe(Record):
    language: Literal["python", "go", "typescript", "bash"]
    base: str
    fix: str
    editable: list[str]
    visible: list[str] = Field(default_factory=list)
    checks: list[Label]
    failing: list[Label]
    prompt: str


def _git(repo: Path, *args: str) -> bytes:
    # Read committed objects only. Never check out a tree, invoke filters or fetch.
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(repo), *args],
        env={"PATH": os.environ["PATH"], "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
        stderr=subprocess.DEVNULL,
        timeout=10,
    )


def snapshot(repo: Path, revision: str, paths: list[str]) -> dict[str, str]:
    if (
        not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", revision)
        or _git(repo, "cat-file", "-t", revision) != b"commit\n"
    ):
        raise ValueError
    files: dict[str, str] = {}
    for path in paths:
        name = Path(path).name
        if (
            not re.fullmatch(
                r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.+-]*/)*[a-zA-Z0-9_][a-zA-Z0-9_.+-]*", path
            )
            or name in files
        ):
            raise ValueError
        row = _git(repo, "ls-tree", "-lz", revision, "--", path)
        header, _, actual = row.partition(b"\t")
        if actual != path.encode() + b"\x00":
            raise ValueError
        mode, kind, oid, size = header.split()
        if mode not in (b"100644", b"100755") or kind != b"blob" or int(size) > tasks.MAX_FILE:
            raise ValueError
        data = _git(repo, "cat-file", "blob", oid.decode())
        if b"\x00" in data:
            raise ValueError
        files[name] = data.decode("utf-8")
    return files


async def admit(root: Path, repo: Path, recipe: Path, *, reuse: bool = False) -> str:
    spec = Recipe.model_validate(tomllib.loads(recipe.read_text()))
    paths = spec.editable + spec.visible
    if (
        not spec.editable
        or len(paths) > 32
        or not spec.prompt.strip()
        or not spec.failing
        or not set(spec.failing) <= set(spec.checks)
        or len(set(spec.checks)) != len(spec.checks)
        or "edit_scope" in spec.checks
    ):
        raise ValueError
    before = snapshot(repo, spec.base, paths)
    # Only the editable blobs can change. Keep base tests and supporting files fixed.
    after = before | snapshot(repo, spec.fix, spec.editable)
    if before == after:
        raise ValueError
    verifier = recipe.with_name("verify.py")
    if verifier.is_symlink() or not verifier.is_file() or verifier.stat().st_size > tasks.MAX_FILE:
        raise ValueError
    parent = root / ".local" / "captures"
    parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)
        task = stage / "task"
        work = task / "workspace"
        work.mkdir(parents=True)
        for name, value in before.items():
            (work / name).write_text(value)
        meta = spec.model_dump(exclude={"prompt", "visible", "editable"})
        meta.update(
            kind="private-v1", source_paths=paths, editable=[Path(f).name for f in spec.editable]
        )
        (task / "task.json").write_text(json.dumps(meta, sort_keys=True))
        (task / "prompt.txt").write_text(spec.prompt)
        (task / "verify.py").write_bytes(verifier.read_bytes())
        name = "private-" + tasks.fingerprint(task)
        destination = parent / name
        if destination.exists():
            if reuse and not destination.is_symlink() and tasks.plan(destination).case == name:
                return name
            raise typer.BadParameter("This case has already been captured.")
        if not await tasks.ready(spec.language):
            raise typer.BadParameter("Required sandbox toolchain unavailable.")
        for label, files, expected in (("base", before, set(spec.failing)), ("fix", after, set())):
            attempt = Attempt(case=name)
            await tasks.grade(task, files, attempt, stage)
            failed = {k for k, ok in attempt.checks.items() if not ok}
            if attempt.status != ("fail" if expected else "pass") or failed != expected:
                raise typer.BadParameter(
                    f"Unexpected {label} verdict. Check the verifier and required failures."
                )
        task.rename(destination)
        return name


def register(app: typer.Typer):
    @app.command("capture-pack")
    def capture_pack(ctx: typer.Context, recipes: list[Path], repo: Path = typer.Option(...)):
        """Verify an ordered collection of explicit recipes for local run task PACK_ID."""
        try:
            names = [asyncio.run(admit(ctx.obj, repo, p, reuse=True)) for p in recipes]
            name = tasks.pack_id(names)
            path = ctx.obj / ".local" / "packs" / (name + ".json")
            if path.exists():
                tasks.select(ctx.obj, "task", name, 1)
            else:
                history.atomic(path, json.dumps(names), create=True)
            typer.echo(name)
        except (OSError, ValueError, subprocess.SubprocessError):
            raise typer.BadParameter(
                "Invalid repair pack. Check recipes, duplicates and captured fixtures."
            ) from None

    @app.command("capture")
    def capture(
        ctx: typer.Context, repo: Path = typer.Option(...), recipe: Path = typer.Option(...)
    ):
        """Verify and capture an explicit private Git repair. See docs/capture.md."""
        try:
            name = asyncio.run(admit(ctx.obj, repo, recipe))
        except (OSError, ValueError, subprocess.SubprocessError):
            typer.echo(
                "Invalid recipe, repository, revision, or files. See docs/capture.md.", err=True
            )
            raise typer.Exit(1) from None
        typer.echo(name)
