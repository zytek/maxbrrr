"""Read-only, versioned assessment of saved jobs. Never execute submitted code."""

import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import typer
from markdown_it import MarkdownIt

from . import adjudication, analysis_tasks, history, tasks
from .domain import Attempt, Run, digest

app = typer.Typer(
    no_args_is_help=True, help="Explain strict grades and audit saved evidence offline."
)
app.command()(adjudication.queue)
app.command()(adjudication.adjudicate)
app.command()(adjudication.decisions)
VERSION = "assessment-v1"
Result = Literal["pass", "fail", "unknown", "blocked", "not_applicable"]
Format = Literal["markdown", "html", "csv", "json"]


@dataclass(frozen=True)
class Requirement:
    name: str
    category: str
    result: Result
    reason: str = ""
    origin: str = "checks"
    required: bool = True


@dataclass(frozen=True)
class Assessment:
    run_id: str
    source_digest: str
    attempt: str
    fixture: str
    family: str
    status: str
    error: str
    requirements: list[Requirement]
    version: str = VERSION


def _result(ok: bool) -> Result:
    return "pass" if ok else "fail"


def family(a: Attempt) -> str:
    if a.case.startswith("app-"):
        return "application"
    if a.case.startswith("private-") or a.case.endswith("-fix"):
        return "repair"
    if a.case.endswith(("-clean", "-review", "-investigation")):
        return a.case.rsplit("-", 1)[1]
    return "other"


def _requirements(a: Attempt, kind: str) -> list[Requirement]:
    checks = a.checks
    rows = []
    malformed = checks.get("answer_format") is False
    categories = {
        "answer_format": "format",
        "edit_scope": "scope",
        "regression_test": "regression",
        "existing_tests": "existing",
        "location": "citation",
        "evidence": "citation",
        "no_pending": "adjudication",
    }
    for name, ok in checks.items():
        category = categories.get(name, kind)
        result = _result(ok)
        reason = ""
        if malformed and name not in ("answer_format", "edit_scope"):
            # v1 emits false verdicts and even true no-false-positive checks
            # when parsing failed. Neither tells us anything about the content.
            result, reason = "unknown", "invalid_format"
        elif name == "no_pending" and not ok:
            result, reason = "unknown", "awaiting_review"
        elif name == "edit_scope" and not ok:
            reason = a.outcomes.get("scope_rejection_v1", "unknown")
        elif name == "regression_test":
            reason = a.outcomes.get("go_regression_v2") or a.outcomes.get("go_regression_v1", "")
        rows.append(Requirement(name, category, result, reason))
    if kind == "repair":
        behavior = [v for k, v in checks.items() if k not in ("edit_scope", "regression_test")]
        functional: Result = "unknown"
        if checks.get("edit_scope") is False:
            functional = "blocked"
        elif checks.get("edit_scope") and behavior:
            functional = _result(all(behavior))
        rows.append(
            Requirement(
                "functional",
                "behavior",
                functional,
                a.error or a.status if functional in ("unknown", "blocked") else "",
                "derived",
                False,
            )
        )
    if not checks:
        rows.append(
            Requirement(
                "grading",
                kind,
                "blocked" if a.error else "unknown",
                a.error or a.status,
                "runner",
                False,
            )
        )
    return rows


def _visible_quotes(task: Path, obj: dict) -> Requirement:
    """Check only the supplied file, line and excerpt against agent-visible source."""

    def result(state: Result, reason: str) -> Requirement:
        return Requirement("visible_quote_v1", "citation", state, reason, "replay", False)

    claims = obj.get("findings", [obj])
    if not claims:
        return result("not_applicable", "no_citations")
    # Enumerate trusted fixture files. Never open a path taken from the answer.
    workspace = task / "workspace"
    visible = {
        f.name: f.read_text().splitlines()
        for f in workspace.iterdir()
        if not f.is_symlink() and f.is_file()
    }
    for claim in claims:
        lines = visible.get(claim["file"])
        if lines is None:
            return result("fail", "file")
        n = claim["line"]
        if not 1 <= n <= len(lines):
            return result("fail", "line")
        if lines[n - 1].strip() != claim["evidence"]:
            return result("fail", "quote")
    return result("pass", "")


def _citation(task: Path, meta: dict, obj: dict) -> str:
    """Only substitute a line number backed by one unique exact quote."""
    lines = [s.strip() for s in (task / "workspace" / meta["file"]).read_text().splitlines()]
    changed = False
    for f in obj.get("findings", [obj]):
        if f["file"] != meta["file"]:
            return "wrong_file"
        count = lines.count(f["evidence"])
        if not count:
            return "missing_quote"
        if count > 1:
            return "ambiguous_quote"
        n = lines.index(f["evidence"]) + 1
        changed |= n != f["line"]
        f["line"] = n
    if not changed:
        return "no_line_change"
    checks, _ = analysis_tasks.score(task, json.dumps(obj))
    return "recovered" if all(checks.values()) else "remaining_failure"


def _bare_finding(task: Path, raw: bytes) -> str:
    """Test one missing review envelope. Never edit, drop or infer finding fields."""
    try:
        obj = json.loads(raw, object_pairs_hook=analysis_tasks._unique)
        analysis_tasks._Finding.model_validate(obj)
        wrapped = json.dumps({"verdict": "defects", "findings": [obj]})
    except (ValueError, TypeError, RecursionError):
        return "not_one_finding"
    checks, _ = analysis_tasks.score(task, wrapped)
    return "recovered" if all(checks.values()) else "remaining_failure"


def _trailing_review(task: Path, text: str) -> Requirement:
    """Check one complete suffix once. Never search for a passing substring."""

    def diagnostic(result: Result, reason: str) -> Requirement:
        return Requirement("trailing_review_v1", "diagnostic", result, reason, "replay", False)

    start = text.find("{")
    if start < 0:
        return diagnostic("not_applicable", "no_object")
    prefix = text[:start]
    suffix = text[start:]
    try:
        # Reject additional documents, nested duplicate keys and trailing commentary.
        obj = json.loads(suffix, object_pairs_hook=analysis_tasks._unique)
        if not prefix.strip():
            return diagnostic("not_applicable", "no_prose")
        if (
            "}" in prefix
            or "```" in prefix
            or prefix.rstrip(" \t")[-1:] != "\n"
            or prefix.lstrip().startswith(("[", '"'))
            or prefix.rstrip().endswith("[")
            or not any(c.isalpha() for c in prefix)
        ):
            return diagnostic("unknown", "ambiguous_prefix")
        analysis_tasks._Review.model_validate(obj)
    except (ValueError, RecursionError, TypeError):
        return diagnostic("unknown", "ambiguous_or_invalid_object")

    checks, metrics = analysis_tasks.score(task, suffix)
    if metrics.get("review_pending"):
        return diagnostic("unknown", "pending_prose_unassessed")
    return diagnostic(_result(all(checks.values())), "prose_unassessed")


def replay(root: Path, archive: Path, run: Run, a: Attempt) -> list[Requirement]:
    """Check the original verdict and provenance before producing diagnostics."""

    def unavailable(reason: str):
        return [Requirement("answer_replay", "evidence", "unknown", reason, "replay", False)]

    if "answer_format" not in a.checks:
        return unavailable("ungraded")
    task = root / "fixtures" / "analysis" / history.valid_id(a.case)
    source = archive / ".local" / "tasks" / run.id / history.valid_id(a.key) / "answer.txt"
    try:
        if tasks.fingerprint(task) != a.fixture:
            return unavailable("fixture_changed")
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 1024 * 1024:
            return unavailable("answer_unavailable")
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != a.answer_hash:
            return unavailable("answer_changed")
        checks, metrics = analysis_tasks.score(task, raw.decode())
        if checks != {k: v for k, v in a.checks.items() if k != "edit_scope"} or any(
            a.metrics.get(k) != v for k, v in metrics.items()
        ):
            return unavailable("score_changed")
        meta = json.loads((task / "task.json").read_text())
        rows = [Requirement("answer_replay", "evidence", "pass", "", "replay", False)]
        if not checks["answer_format"]:
            if (
                meta["kind"] in ("review", "clean")
                and a.status == "fail"
                and a.error == "requirements"
                and a.checks.get("edit_scope") is True
            ):
                rows.append(_trailing_review(task, raw.decode()))
                if meta["kind"] == "clean":
                    return rows
                result = _bare_finding(task, raw)
                rows.append(
                    Requirement(
                        "bare_finding_v1",
                        "diagnostic",
                        _result(result == "recovered"),
                        result,
                        "replay",
                        False,
                    )
                )
            return rows
        obj = json.loads(raw, object_pairs_hook=analysis_tasks._unique)
        if a.checks.get("edit_scope") is True:
            rows.append(_visible_quotes(task, obj))
        if meta["kind"] == "review" and meta["defects"]:
            # Detect known behavior independently of file and line attribution.
            found = set()
            for f in obj["findings"]:
                probe = meta["probes"].get(f["trigger"])
                if (
                    probe
                    and "defect" in probe
                    and f["expected"] == probe["expected"]
                    and f["actual"] == probe["actual"]
                ):
                    found.add(probe["defect"])
            rows.append(
                Requirement(
                    "all_witnesses",
                    "diagnosis",
                    _result(found == set(meta["defects"])),
                    "",
                    "replay",
                    False,
                )
            )
        if a.status == "fail" and a.error == "requirements" and a.checks.get("edit_scope"):
            reason = _citation(task, meta, obj)
            rows.append(
                Requirement(
                    "line_only_recovery",
                    "diagnostic",
                    _result(reason == "recovered"),
                    reason,
                    "replay",
                    False,
                )
            )
        return rows
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return unavailable("invalid_evidence")


def project(run: Run, *, root: Path | None = None, archive: Path | None = None) -> list[Assessment]:
    source = digest(run.model_dump())
    out = []
    for a in run.attempts:
        kind = family(a)
        rows = _requirements(a, kind)
        if root and archive and kind in ("review", "investigation", "clean"):
            rows.extend(replay(root, archive, run, a))
        out.append(
            Assessment(run.id, source, a.key, a.fixture, kind, a.status, a.error or "", rows)
        )
    return out


def breakdown(jobs: list[Assessment]) -> str:
    passed = sum(a.status == "pass" for a in jobs)
    evaluated = sum(a.status in ("pass", "fail") for a in jobs)
    out = [
        f"Strict **{passed}/{len(jobs)}** · resolved {evaluated}/{len(jobs)} · unresolved {len(jobs) - evaluated}.",
        "",
        "| Family | Check | Pass / observed | Unknown | Blocked |",
        "|---|---|---:|---:|---:|",
    ]
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    reasons = Counter()
    for a in jobs:
        for c in a.requirements:
            counts[a.family, c.name][c.result] += 1
            if c.reason:
                reasons[c.name, c.reason] += 1
    for (kind, name), n in sorted(counts.items()):
        out.append(
            f"| {kind} | {name} | {n['pass']}/{n['pass'] + n['fail']} | {n['unknown']} | {n['blocked']} |"
        )
    if reasons:
        out.append("")
        out.extend(f"- {k} · {r} × {n}" for (k, r), n in sorted(reasons.items()))
    out.extend(
        [
            "",
            "Functional repairs exclude the regression-test obligation. Diagnostic results never change strict grades. Missing or invalid answers cannot earn a citation recovery.",
        ]
    )
    return "\n".join(out)


def render(groups: dict[str, list[Assessment]], fmt: Format) -> str:
    if fmt == "json":
        return json.dumps({g: [asdict(a) for a in jobs] for g, jobs in groups.items()}, indent=2)
    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            [
                "group",
                *(k for k in Assessment.__annotations__ if k != "requirements"),
                *Requirement.__annotations__,
            ]
        )
        for g, jobs in groups.items():
            for a in jobs:
                data = asdict(a)
                for c in data.pop("requirements"):
                    writer.writerow([g, *data.values(), *c.values()])
        return output.getvalue().rstrip()
    parts = [f"# Requirement breakdown · {VERSION}"]
    for g, jobs in groups.items():
        parts.extend([f"## {g}", breakdown(jobs)])
    md = "\n\n".join(parts)
    if fmt == "html":
        return '<!doctype html><meta charset="utf-8"><title>Pi assessment</title>' + MarkdownIt(
            "commonmark", {"html": False}
        ).enable("table").render(md)
    return md


def _emit(text: str, save: Path | None):
    if save:
        history.atomic(save, text + "\n", create=True)
        typer.echo(f"Saved {save}")
    else:
        typer.echo(text)


@app.command()
def report(
    ctx: typer.Context,
    ids: list[str],
    archive: Path | None = None,
    citations: bool = False,
    format: Format = "markdown",
    save: Path | None = None,
):
    """Explain one or more run IDs separately. --citations checks private answers."""
    root: Path = ctx.obj
    archive = archive or root
    try:
        if len(set(ids)) != len(ids):
            raise ValueError
        groups = {
            i: project(history.read(archive, i), root=root, archive=archive if citations else None)
            for i in ids
        }
        _emit(render(groups, format), save)
    except (ValueError, OSError, TypeError) as exc:
        raise typer.BadParameter(
            "Invalid or missing run, duplicate ID or unavailable output."
        ) from exc


# These explicit cohorts preserve deployment changes. No time comparison or promotion.
_COHORTS = {
    "infernix-q4low": ("inqdayal", "inqdaybl"),
    "infernix-flash256m": ("inf256bm", "inf256daym"),
    "infernix-flash256l": ("inf256bl", "inf256dayl"),
}


def _december_fixture(task: Path) -> str:
    # v1 is pinned only for the frozen December ledger. Live replays never
    # substitute legacy inputs, scoring rules or grader code.
    if task.name == "go-cancellation-fix":
        return "115ff54281d642dcef34ac821b39db984287b171de435942f7f18332ccff45ef"
    return tasks.fingerprint(task)


def december_groups(root: Path, archive: Path | None):
    with (root / "reports/2026-12-25-pi.csv").open() as f:
        ledger = [
            r
            for r in csv.DictReader(f)
            if r["protocol"] == "full-v1" and r["variant"] == "original"
        ]
    fixtures = tasks.fixtures(root)
    groups = {}
    for profile, tags in _COHORTS.items():
        rows = [r for r in ledger if r["tag"] in tags]
        if sorted(int(r["seed_requested"]) for r in rows) != [101, 202, 303, 404, 505]:
            raise ValueError
        group = []
        for r in rows:
            if archive is None:
                continue
            run = history.read(archive, r["id"])
            if (
                run.protocol != r["protocol"]
                or run.profile != profile
                or run.settings.get("seed") != int(r["seed_requested"])
                or run.settings.get("reasoning") != r["effort"]
                or [a.key for a in run.attempts] != [f"{k}.1" for k in tasks.CORE]
                or sum(a.status == "pass" for a in run.attempts) != int(r["passed"])
                or len(run.attempts) != int(r["attempts"])
                or any(_december_fixture(fixtures[a.case]) != a.fixture for a in run.attempts)
            ):
                raise ValueError
            group.extend(project(run, root=root, archive=archive))
        if archive is None:
            typer.echo(
                f"{profile} · {sum(int(r['passed']) for r in rows)}/{sum(int(r['attempts']) for r in rows)} strict"
            )
        groups[profile] = group
    return groups


@app.command()
def december(
    ctx: typer.Context,
    archive: Path | None = None,
    format: Format = "markdown",
    save: Path | None = None,
):
    """Import the December 15-run cohort into a separate assessment, never live history."""
    root: Path = ctx.obj
    try:
        if archive is None:
            if save or format != "markdown":
                raise ValueError
            december_groups(root, None)
            typer.echo(
                "Ledger only. Use --archive DIR for per-check grades and private citation replay."
            )
            return
        _emit(render(december_groups(root, archive), format), save)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise typer.BadParameter(
            "Check the ledger, fixture revisions, archive IDs, counts and output path."
        ) from exc
