"""Offline repeat campaigns pinned by immutable pilot and result digests."""

import asyncio
from pathlib import Path
from typing import Literal

import typer
from pydantic import Field

from . import config, history, repeats, research
from .domain import Label, Record, Run, digest

app = typer.Typer(no_args_is_help=True)


class Reference(Record):
    id: Label
    sha256: str

    def load(self, root: Path) -> Run:
        r = history.read(root, self.id)
        if digest(r.model_dump()) != self.sha256:
            raise ValueError("Source record changed")
        return r


def reference(root: Path, key: str) -> Reference:
    return Reference(id=key, sha256=digest(history.read(root, key).model_dump()))


class Plan(Record):
    version: Literal["campaign-v1"] = "campaign-v1"
    pilots: tuple[Reference, Reference]
    count: int = Field(ge=1, le=1000)
    first_seed: int = Field(ge=0, le=repeats.MAX_SEED)
    seeded: bool
    target_pp: float = Field(gt=0, le=100)
    criterion: Literal["strict-pass-rate"] = "strict-pass-rate"

    def slots(self):
        return {
            f"{side}{i}": (
                int(side == "B"),
                launch,
                self.first_seed + i - 1 if self.seeded else None,
            )
            for i, side, launch in repeats.schedule(self.count)
        }


class Entry(Record):
    slot: Label
    run: Reference
    retry_of: Label | None = None


def folder(root: Path, name: str):
    return root / ".local" / "campaigns" / history.valid_id(name)


def reconcile(root: Path, plan: Plan, entries: list[Entry]):
    pilots = [p.load(root) for p in plan.pilots]
    repeats.validate([[r] for r in pilots])
    if plan.first_seed + plan.count - 1 > repeats.MAX_SEED or any(
        not r.ended or r.interrupted or r.conflicts or any(not a.fixture for a in r.attempts)
        for r in pilots
    ):
        raise ValueError("Need complete pilot plans and valid seeds")
    slots = plan.slots()
    original: dict[str, Run] = {}
    seen = {r.id for r in pilots}
    launches = {}
    for entry in entries:
        r = entry.run.load(root)
        if entry.slot not in slots or r.id in seen:
            raise ValueError("Unknown slot or reused run")
        seen.add(r.id)
        side, launch, seed = slots[entry.slot]
        pilot = pilots[side]
        if (
            r.change != launch
            or r.profile != pilot.profile
            or repeats.dimensions(r) != repeats.dimensions(pilot)
            or r.settings.get("seed") != seed
            or not r.settings.get("seed_override")
        ):
            raise ValueError("Configuration, launch label or seed differs")
        repeats.validate([[pilot], [r]])
        if entry.retry_of:
            if entry.slot not in original or original[entry.slot].id != entry.retry_of:
                raise ValueError("Invalid retry link")
            continue
        if entry.slot in original:
            raise ValueError("Already recorded. Link retries explicitly.")
        identity = r.evidence.get("launch_id")
        if identity and (
            launches.setdefault(launch, identity) != identity
            or len(set(launches.values())) != len(launches)
        ):
            raise ValueError("Conflicting launch evidence")
        original[entry.slot] = r
    for side in "AB":
        group = [r for slot, r in original.items() if slot.startswith(side)]
        if group:
            repeats.validate([group])
    return pilots, original


def read(root: Path, name: str):
    path = folder(root, name)
    plan = Plan.model_validate_json((path / "plan.json").read_bytes())
    if digest(plan.model_dump()) != name:
        raise ValueError("Plan changed")
    entries = []
    for i, file in enumerate(sorted(path.glob("entry-*.json"))):
        if file.name != f"entry-{i:08}.json":
            raise ValueError("Journal gap")
        entries.append(Entry.model_validate_json(file.read_bytes()))
    return plan, entries


@app.command()
def create(
    ctx: typer.Context,
    a: str,
    b: str,
    count: int = typer.Option(5, min=1, max=1000),
    first_seed: int = typer.Option(101, min=0, max=repeats.MAX_SEED),
    seeded: bool = False,
    target_pp: float = typer.Option(5, min=0.01, max=100),
):
    """Pin two representative pilot IDs. Neither counts toward the new experiment."""
    try:
        plan = Plan(
            pilots=(reference(ctx.obj, a), reference(ctx.obj, b)),
            count=count,
            first_seed=first_seed,
            seeded=seeded,
            target_pp=target_pp,
        )
        reconcile(ctx.obj, plan, [])
        name = digest(plan.model_dump())
        history.atomic(
            folder(ctx.obj, name) / "plan.json", plan.model_dump_json(indent=2), create=True
        )
        typer.echo(name)
    except (ValueError, OSError):
        raise typer.BadParameter(
            "Invalid or incompatible pilots, seed range, or existing plan."
        ) from None


@app.command()
def record(ctx: typer.Context, name: str, slot: str, run: str, retry_of: str | None = None):
    """Append a saved run to a side and repeat (e.g. B2). Retries remain separate."""
    try:
        plan, entries = read(ctx.obj, name)
        entry = Entry(slot=slot, run=reference(ctx.obj, run), retry_of=retry_of)
        reconcile(ctx.obj, plan, [*entries, entry])
        history.atomic(
            folder(ctx.obj, name) / f"entry-{len(entries):08}.json",
            entry.model_dump_json(),
            create=True,
        )
        typer.echo(f"Recorded {slot} · {run}")
    except (ValueError, OSError):
        raise typer.BadParameter(
            "Check plan, source hashes, slot, profile, launch, seed and retry link. Reload status before retrying."
        ) from None


@app.command()
def status(ctx: typer.Context, name: str):
    """Revalidate all records, show outstanding slots and report original results."""
    try:
        plan, entries = read(ctx.obj, name)
        pilots, original = reconcile(ctx.obj, plan, entries)
        groups: list[list[Run]] = [[], []]
        typer.echo(
            f"campaign-v1 · {pilots[0].protocol} · {plan.criterion} · target ±{plan.target_pp:g} pp"
        )
        next_slot = None
        for slot, (side, launch, seed) in plan.slots().items():
            flags = f"--seed {seed}" if seed is not None else "--unseeded"
            peer = original.get(("A" if side else "B") + slot[1:])
            if peer and peer.evidence.get("input_digest") and slot not in original:
                flags += f" --inputs {peer.id}"
            state = "outstanding"
            if r := original.get(slot):
                groups[side].append(r)
                state = f"{r.id} · " + (
                    "complete" if r.ended and not r.interrupted else "incomplete"
                )
                if any(a.status not in ("pass", "fail") for a in r.attempts):
                    state += " · unresolved"
                if any(a.status == "fail" for a in r.attempts):
                    state += " · failed cases"
                if not r.evidence.get("launch_id"):
                    state += " · launch unverified"
            elif not next_slot:
                next_slot = slot
            typer.echo(f"{slot} · {pilots[side].profile} --change {launch} {flags} · {state}")
        typer.echo(f"Next outstanding slot · {next_slot or 'none'}")
        for e in entries:
            if e.retry_of:
                typer.echo(f"Excluded retry {e.run.id} of {e.retry_of}")
        if all(groups):
            typer.echo(repeats.render(groups, plan.count, plan.target_pp))
        else:
            for label, group in zip("AB", groups, strict=True):
                if group:
                    typer.echo("\n".join(repeats.summarize(label, group, plan.count)))
    except (ValueError, OSError):
        raise typer.BadParameter(
            "Campaign or source evidence missing, incompatible or changed."
        ) from None


async def check_endpoint(root: Path, pilot: Run, seed: int | None, evidence: Path | None):
    _, p = config.load_profile(root, pilot.profile, None, None)
    if seed is None:
        p.sampling.pop("seed", None)
    else:
        p.sampling["seed"] = seed
    async with config.profile_client(5, p) as http:
        observed = await config.discover(http, p)
    if p.engine != pilot.engine or observed.get("model") != pilot.model:
        raise ValueError
    declared = config.settings(p, False, float(str(pilot.settings["timeout_s"])))
    if any(
        pilot.settings.get(k) != v for k, v in declared.items() if k not in ("seed", "concurrency")
    ):
        raise ValueError
    if any(
        k in pilot.settings and k not in declared
        for k in ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "frequency_penalty")
    ):
        raise ValueError
    if evidence:
        config.attest(evidence, p, observed)
    if p.review:
        review = research.read(root, p)
        observed["review_digest"] = digest(review.model_dump())
        if evidence:
            research.launch_evidence(
                evidence,
                p,
                review,
                observed,
                p.reasoning,
                suite=pilot.protocol.removesuffix("-v1"),
                unified=bool(pilot.settings.get("quality_budget")),
            )
    for key, value in pilot.evidence.items():
        tracked = key.startswith(("runtime_", "recipe_", "operator_")) or key in (
            "context",
            "review_digest",
            "thinking_budget",
            "adapter",
            "adapter_sha256",
        )
        if (
            tracked
            and key not in ("operator_captured_at", "operator_source")
            and observed.get(key) != value
        ):
            raise ValueError
    if config.conflicts(p, pilot.settings, observed) or (
        pilot.evidence.get("launch_id") and not observed.get("launch_id")
    ):
        raise ValueError
    return observed


@app.command()
def check(ctx: typer.Context, name: str, evidence: Path | None = None):
    """Read advertised endpoint metadata for the next outstanding slot. No generation."""
    try:
        plan, entries = read(ctx.obj, name)
        pilots, original = reconcile(ctx.obj, plan, entries)
        for slot, (side, launch, seed) in plan.slots().items():
            if slot in original:
                continue
            observed = asyncio.run(check_endpoint(ctx.obj, pilots[side], seed, evidence))
            identity = observed.get("launch_id")
            if identity and any(
                (r.change == launch) != (r.evidence["launch_id"] == identity)
                for r in original.values()
                if r.evidence.get("launch_id")
            ):
                raise ValueError
            unknown = ", ".join(k for k in config.CRITICAL if k not in observed)
            typer.echo(
                f"{slot} · advertised model matched · launch {identity or 'unverified'} · unknown {unknown or 'none'}"
            )
            return
        typer.echo("No outstanding slots.")
    except (ValueError, OSError, KeyError, TypeError):
        raise typer.BadParameter(
            "Campaign, profile, endpoint or launch evidence missing or inconsistent."
        ) from None
