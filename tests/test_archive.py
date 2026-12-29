"""One complete offline evidence chain. Only temporary, invented data."""

import json

import pytest
from typer.testing import CliRunner

from maxbrrr import archive
from maxbrrr.cli import app
from maxbrrr.domain import Attempt, Run, digest


def write(root, collection, row):
    folder = root / collection
    folder.mkdir(exist_ok=True)
    (folder / (row["id"] + ".json")).write_text(json.dumps(row))


@pytest.fixture
def chain(tmp_path):
    run = Run(
        id="one",
        engine="sample",
        profile="example",
        model="demo",
        evaluator="offline",
        protocol="speed-v1",
        settings={"target": "spark", "quantization": "fp8"},
        attempts=[Attempt(case="a", status="fail"), Attempt(case="b", status="interrupted")],
    )
    write(tmp_path, "results", run.model_dump())
    source = {
        "title": "Engine docs",
        "url": "https://example.org/v1",
        "accessed": "2026-01-01",
        "revision": "v1",
        "locator": "Table 2",
    }
    write(
        tmp_path,
        "catalog",
        {
            "version": 1,
            "id": "docs",
            "kind": "engine",
            "name": "Example",
            "revision": "v1",
            "sources": [source],
            "cache": "prefix",
            "prediction": None,
            "reasoning": {"low": "alias"},
            "prompt_changes": None,
            "claims": {
                "rate": {
                    "kind": "performance",
                    "workload": "decode",
                    "metric": "rate",
                    "value": 10,
                    "unit": "tok/s",
                    "hardware": None,
                    "precision": None,
                    "conditions": "batch 1",
                    "source": source,
                }
            },
            "limitations": "clock unknown",
        },
    )
    write(
        tmp_path,
        "recipes",
        {
            "version": 1,
            "id": "recipe",
            "profile": "example",
            "model": "demo",
            "engine": "sample",
            "target": "spark",
            "quantization": "fp8",
            "parameters": {"draft": None},
            "catalog": ["docs"],
            "runs": ["one"],
            "limitations": "No repeat.",
        },
    )
    result = CliRunner().invoke(app, ["--root", str(tmp_path), "archive", "cite", "one"])
    assert json.loads(result.output) == {"one": digest(run.model_dump())}
    write(
        tmp_path,
        "insights",
        {
            "version": 1,
            "id": "draft",
            "created": "2026-01-02T00:00:00Z",
            "author": "codex",
            "analyzer": "example",
            "method": "paired-v1",
            "status": "draft",
            "question": "How fast?",
            "runs": json.loads(result.output),
            "catalog": ["docs"],
            "comparisons": [
                {
                    "catalog": "docs",
                    "claim": "rate",
                    "run": "one",
                    "metric": "decode_tps",
                    "comparability": "unknown",
                    "rationale": "Missing counters.",
                }
            ],
            "finding": "Insufficient coverage.",
            "limitations": "No successful trials.",
            "recommended_recipe": None,
        },
    )
    return tmp_path


def test_chain(chain):
    assert archive.validate(chain) == {
        "catalog": 1,
        "recipes": 1,
        "results": 1,
        "insights": 1,
        "findings": 0,
    }
    (chain / ".local").mkdir()
    (chain / ".local" / "secret.json").write_text("private")
    result = CliRunner().invoke(app, ["--root", str(chain), "archive", "check"])
    assert result.exit_code == 0 and "private" not in result.output
    for collection in archive.SCHEMAS:
        result = CliRunner().invoke(app, ["archive", "schema", collection])
        assert json.loads(result.output)["additionalProperties"] is False


@pytest.mark.parametrize(
    ("collection", "change"),
    [
        ("results", {"interrupted": True}),
        ("results", {"version": 2}),
        ("catalog", {"claims": {}}),
        ("catalog", {"prompt": "private"}),
        ("recipes", {"target": "strix"}),
        ("recipes", {"quantization": "bf16"}),
        ("insights", {"recommended_recipe": "missing"}),
        ("insights", {"supersedes": "draft"}),
        ("insights", {"catalog": []}),
        ("insights", {"created": "2026-01-02"}),
    ],
)
def test_invalid_chain(chain, collection, change):
    (path,) = (chain / collection).glob("*.json")
    row = json.loads(path.read_text())
    row.update(change)
    path.write_text(json.dumps(row))
    with pytest.raises(archive.Invalid):
        archive.validate(chain)


def test_refuse_link_and_source_credentials(chain):
    (chain / "results" / "ignored.json").symlink_to(chain / "results" / "one.json")
    with pytest.raises(archive.Invalid):
        archive.validate(chain)
    with pytest.raises(ValueError):
        archive.Source(
            title="docs",
            url="https://token@example.com/page",
            accessed="2026-01-01",
            revision=None,
            locator="table",
        )


def test_archived_openrouter_parent_requires_matching_inputs(tmp_path):
    run = Run(
        id="child",
        engine="openrouter",
        profile="hosted",
        model="demo",
        evaluator="offline",
        protocol="full-v1",
        settings={},
        attempts=[],
        parent="control",
        evidence={"input_digest": "1" * 64},
    )
    write(tmp_path, "results", run.model_dump())
    path = tmp_path / "archived-parents.json"
    with pytest.raises(archive.Invalid):
        archive.validate(tmp_path)
    for inputs in (
        {"control": "2" * 64},
        {"control": "1" * 64, "other": "3" * 64},
        {"control": "1" * 64},
    ):
        path.write_text(json.dumps({"version": 1, "commit": "a" * 40, "inputs": inputs}))
        if inputs == {"control": "1" * 64}:
            assert archive.validate(tmp_path)["results"] == 1
        else:
            with pytest.raises(archive.Invalid):
                archive.validate(tmp_path)
    run.engine = "infernix"
    write(tmp_path, "results", run.model_dump())
    with pytest.raises(archive.Invalid):
        archive.validate(tmp_path)


def test_card_findings_preserve_sources_and_supersede(chain):
    note = {
        "version": 1,
        "id": "note",
        "created": "2026-01-03T00:00:00Z",
        "author": "codex",
        "catalog": ["docs"],
        "title": "Limit check",
        "observation": "Observed a timeout.",
        "recommendation": "Test a longer deadline.",
        "limitations": "One case.",
        "sources": [],
        "runs": json.loads((chain / "insights/draft.json").read_text())["runs"],
    }
    write(chain, "findings", note)
    write(
        chain,
        "findings",
        dict(note, id="revision", created="2026-01-04T00:00:00Z", supersedes="note"),
    )
    result = CliRunner().invoke(app, ["--root", str(chain), "archive", "card", "docs"])
    data = json.loads(result.output)
    assert data["card"]["claims"]["rate"]["value"] == 10
    assert [n["id"] for n in data["findings"]] == ["revision"]
    for change in (
        {"catalog": ["missing"]},
        {"runs": {"one": "0" * 64}},
        {"supersedes": "revision"},
    ):
        write(chain, "findings", {**note, **change})
        with pytest.raises(archive.Invalid):
            archive.validate(chain)
    write(chain, "findings", {**note, "archive_commit": "a" * 40})
    assert archive.validate(chain)["findings"] == 2
    with pytest.raises(archive.Invalid):
        archive.validate(chain, verify_archived=True)
