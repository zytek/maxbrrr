"""Portable, offline contracts for the results checkout. Never read private artifacts."""

import json
import subprocess
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import typer
from pydantic import AwareDatetime, Field, StringConstraints, ValidationError, field_validator

from .domain import Label, Record, Run, Value, digest

app = typer.Typer(
    no_args_is_help=True, help="Check shared records and export JSON Schemas offline."
)
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Hash = Annotated[str, StringConstraints(pattern="^[a-f0-9]{64}$")]


class Source(Record):
    title: Text
    url: Text
    accessed: date
    revision: Text | None
    locator: Text

    @field_validator("url")
    @classmethod
    def public_url(cls, value):
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username is not None or url.query:
            raise ValueError("use a public HTTPS permalink")
        return value


class Claim(Record):
    kind: Literal["score", "performance", "cost"]
    workload: Text
    metric: Label
    value: float
    unit: Text
    hardware: Text | None
    precision: Text | None
    conditions: Text
    source: Source


class Catalog(Record):
    """One dated look at a model, engine or hosted endpoint."""

    version: Literal[1]
    id: Label
    kind: Literal["model", "engine", "endpoint"]
    name: Text
    revision: Text | None
    sources: list[Source] = Field(min_length=1)
    cache: Text | None
    prediction: Text | None
    reasoning: dict[Label, Text] | None
    prompt_changes: Text | None
    claims: dict[Label, Claim]
    limitations: Text


class Recipe(Record):
    """Operator's description of one tested configuration, separate from runtime evidence."""

    version: Literal[1]
    id: Label
    target: Label
    profile: Label
    engine: Label
    model: Label
    quantization: Label | None
    parameters: dict[Label, Value]
    catalog: list[Label]
    runs: list[Label] = Field(min_length=1)
    limitations: Text


class Comparison(Record):
    catalog: Label
    claim: Label
    run: Label
    metric: Label
    comparability: Literal["matched", "context-only", "unknown"]
    rationale: Text


class Insight(Record):
    version: Literal[1]
    id: Label
    created: AwareDatetime
    author: Literal["human", "codex"]
    analyzer: Label
    method: Text
    status: Literal["draft", "reviewed"]
    question: Text
    runs: dict[Label, Hash] = Field(min_length=1)
    catalog: list[Label]
    comparisons: list[Comparison]
    finding: Text
    limitations: Text
    recommended_recipe: Label | None
    supersedes: Label | None = None


Commit = Annotated[str, StringConstraints(pattern="^[a-f0-9]{40}$")]


class Finding(Record):
    """Dated operating observations, separate from the upstream card and claims."""

    version: Literal[1]
    id: Label
    created: AwareDatetime
    author: Literal["human", "codex"]
    catalog: list[Label] = Field(min_length=1)
    title: Text
    observation: Text
    recommendation: Text
    limitations: Text
    sources: list[Source]
    runs: dict[Label, Hash] = Field(min_length=1)
    archive_commit: Commit | None = None
    supersedes: Label | None = None


SCHEMAS = {
    "results": Run,
    "catalog": Catalog,
    "recipes": Recipe,
    "insights": Insight,
    "findings": Finding,
}


@app.command()
def schema(collection: str):
    """Print the version 1 JSON Schema for a collection."""
    if collection not in SCHEMAS:
        raise typer.BadParameter("Choose results, catalog, recipes, insights or findings.")
    contract = SCHEMAS[collection].model_json_schema()
    if collection == "results":
        # Run supplies defaults at allocation. Persisted files must carry these fields.
        contract["required"].extend(["version", "id", "created"])
    typer.echo(json.dumps(contract, indent=2))


class Invalid(ValueError):
    """A fixed diagnostic, without untrusted record content."""


def records[T: Run | Catalog | Recipe | Insight | Finding](
    root: Path, folder: str, kind: type[T]
) -> dict[str, T]:
    directory = root / folder
    if directory.is_symlink():
        raise Invalid("Linked collection")
    result = {}
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            raise Invalid("Linked or invalid record")
        try:
            row = kind.model_validate_json(path.read_bytes(), strict=True)
        except ValidationError as exc:
            fields = ", ".join(
                str(e["loc"][0]) if e["loc"] and e["loc"][0] in kind.model_fields else "record"
                for e in exc.errors()[:3]
            )
            raise Invalid(f"{folder} record {path.name} has invalid fields ({fields})") from None
        if not {"version", "id"} <= row.model_fields_set or (
            isinstance(row, Run) and "created" not in row.model_fields_set
        ):
            raise Invalid(f"{folder} record missing version or identity")
        if row.id != path.stem or row.id in result:
            raise Invalid(f"{folder} filename or identity mismatch")
        result[row.id] = row
    return result


class ArchivedParents(Record):
    """Provenance only. Archived scores are never candidates for an active baseline."""

    version: Literal[1]
    commit: Commit
    inputs: dict[Label, Hash] = Field(min_length=1)


def _archived_run(root: Path, commit: str, rid: str) -> Run:
    try:
        raw = subprocess.check_output(
            ["git", "cat-file", "blob", f"{commit}:results/{rid}.json"],
            cwd=root,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        run = Run.model_validate_json(raw, strict=True)
    except (OSError, subprocess.SubprocessError, ValidationError):
        raise Invalid(f"Archived run {rid} is missing or invalid") from None
    if run.id != rid:
        raise Invalid("Archived run identity mismatch")
    return run


def _parents(root: Path, runs: dict[str, Run], verify_archived: bool):
    path = root / "archived-parents.json"
    archived = {}
    if path.is_symlink():
        raise Invalid("Linked parent index")
    if path.exists():
        try:
            index = ArchivedParents.model_validate_json(path.read_bytes(), strict=True)
            archived = index.inputs
            if verify_archived:
                for rid, expected in archived.items():
                    if (
                        _archived_run(root, index.commit, rid).evidence.get("input_digest")
                        != expected
                    ):
                        raise Invalid(f"{rid} has a different archived input")
        except ValidationError:
            raise Invalid("Invalid archived parent index") from None
    used = set()
    for run in runs.values():
        if not run.parent:
            continue
        if run.parent == run.id:
            raise Invalid(f"{run.id} has an invalid parent")
        if run.parent in runs:
            continue
        if (
            run.engine != "openrouter"
            or run.parent not in archived
            or run.evidence.get("input_digest") != archived[run.parent]
        ):
            raise Invalid(f"{run.id} has an invalid parent")
        used.add(run.parent)
    if used != archived.keys():
        raise Invalid("Unused or active archived parent")


def validate(root: Path, *, verify_archived: bool = False) -> dict[str, int]:
    if not root.is_dir():
        raise Invalid("Missing data root")
    runs = records(root, "results", Run)
    catalog = records(root, "catalog", Catalog)
    recipes = records(root, "recipes", Recipe)
    insights = records(root, "insights", Insight)
    _parents(root, runs, verify_archived)
    findings = records(root, "findings", Finding)
    replaced = set()
    for note in findings.values():
        if set(note.catalog) - catalog.keys() or len(set(note.catalog)) != len(note.catalog):
            raise Invalid(f"{note.id} has missing or duplicate cards")
        if note.supersedes:
            older = findings.get(note.supersedes)
            if (
                not older
                or older.created >= note.created
                or set(older.catalog) != set(note.catalog)
                or older.id in replaced
            ):
                raise Invalid(f"{note.id} must replace one earlier finding on the same cards")
            replaced.add(older.id)
        for rid, expected in note.runs.items():
            if note.archive_commit:
                if not verify_archived:
                    continue
                cited = _archived_run(root, note.archive_commit, rid)
            else:
                cited = runs.get(rid)
            if not cited or digest(cited.model_dump()) != expected:
                raise Invalid(f"{note.id} cites a missing or changed run")
    for run in runs.values():
        if len({a.key for a in run.attempts}) != len(run.attempts):
            raise Invalid(f"{run.id} has duplicate attempts")
    for recipe in recipes.values():
        if set(recipe.catalog) - catalog.keys() or len(set(recipe.runs)) != len(recipe.runs):
            raise Invalid(f"{recipe.id} has missing sources or duplicate runs")
        for rid in recipe.runs:
            r = runs.get(rid)
            if (
                r is None
                or (r.profile, r.engine, r.model) != (recipe.profile, recipe.engine, recipe.model)
                or r.settings.get("target", recipe.target) != recipe.target
                or r.settings.get("quantization", recipe.quantization) != recipe.quantization
                or (r.engine == "openrouter") != (recipe.target == "openrouter")
            ):
                raise Invalid(f"{recipe.id} has missing or incompatible run evidence")
    for note in insights.values():
        if set(note.catalog) - catalog.keys():
            raise Invalid(f"{note.id} has missing sources")
        for rid, expected in note.runs.items():
            if rid not in runs or digest(runs[rid].model_dump()) != expected:
                raise Invalid(f"{note.id} cites a missing or changed run")
        for pair in note.comparisons:
            if (
                pair.run not in note.runs
                or pair.catalog not in note.catalog
                or pair.claim not in catalog[pair.catalog].claims
            ):
                raise Invalid(f"{note.id} cites an unknown comparison")
        if note.recommended_recipe:
            recipe = recipes.get(note.recommended_recipe)
            if not recipe or not set(recipe.runs).intersection(note.runs):
                raise Invalid(f"{note.id} recommends an uncited recipe")
        if note.supersedes:
            previous = insights.get(note.supersedes)
            if not previous or previous.created >= note.created:
                raise Invalid(f"{note.id} must supersede an earlier insight")
    return {
        "results": len(runs),
        "catalog": len(catalog),
        "recipes": len(recipes),
        "insights": len(insights),
        "findings": len(findings),
    }


@app.command()
def cite(ctx: typer.Context, ids: list[str]):
    """Print the run IDs and canonical digests for an insight."""
    from .history import read

    try:
        typer.echo(
            json.dumps({rid: digest(read(ctx.obj, rid).model_dump()) for rid in ids}, indent=2)
        )
    except (ValueError, OSError):
        raise typer.BadParameter("Missing or invalid run.") from None


@app.command()
def card(ctx: typer.Context, id: str):
    """Show the original card and current findings, keeping their provenance distinct."""
    try:
        root = ctx.obj
        validate(root)
        original = records(root, "catalog", Catalog).get(id)
        if not original:
            raise Invalid("Unknown card")
        notes = records(root, "findings", Finding).values()
        replaced = {n.supersedes for n in notes}
        current = [
            n.model_dump(mode="json")
            for n in sorted(notes, key=lambda n: (n.created, n.id), reverse=True)
            if id in n.catalog and n.id not in replaced
        ]
        typer.echo(
            json.dumps({"card": original.model_dump(mode="json"), "findings": current}, indent=2)
        )
    except (Invalid, OSError):
        raise typer.BadParameter("Unknown card or invalid archive. Run archive check.") from None


@app.command()
def check(ctx: typer.Context, verify_archived: bool = False):
    """Check all records. Use --verify-archived to read cited commits from local Git."""
    try:
        typer.echo(json.dumps(validate(ctx.obj, verify_archived=verify_archived)))
    except Invalid as exc:
        raise typer.BadParameter(str(exc)) from None
    except OSError:
        raise typer.BadParameter("Cannot read archive.") from None
