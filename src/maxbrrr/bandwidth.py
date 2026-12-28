"""Standalone streaming copy diagnostic. No inference endpoint or generated code."""

import hashlib
import json
import os
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

import typer

from . import history, inventory, sensors
from .domain import identifier, utc


def summarize(rows: list[dict], mib: int):
    # Both the read and the write count as useful bytes, in decimal GB/s.
    per_copy = 2 * mib * 2**20 / 1e9
    for row in rows:
        row["gb_s"] = per_copy * row["copies"] / row["seconds"]
    rates = [row["gb_s"] for row in rows]
    return {
        "sustained_gb_s": per_copy
        * sum(row["copies"] for row in rows)
        / sum(row["seconds"] for row in rows),
        "median_gb_s": statistics.median(rates),
        "min_gb_s": min(rates),
        "max_gb_s": max(rates),
        "first_gb_s": rates[0],
        "last_gb_s": rates[-1],
    }


def measure(cuda: bool, seconds: int, mib: int, threads: int):
    source = Path(__file__).with_name("copy_bandwidth.cpp")
    compiler = shutil.which("nvcc" if cuda else "g++")
    if not compiler:
        raise ValueError("Install nvcc for CUDA or g++ with OpenMP for CPU.")
    flags = ["-x", "cu", "-arch=native"] if cuda else ["-fopenmp"]
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "copy"
        subprocess.run(
            [compiler, "-O3", "-std=c++17", *flags, str(source), "-o", str(binary)],
            check=True,
            timeout=180,
        )
        rows = []
        with subprocess.Popen(
            [str(binary), str(seconds), str(mib), str(threads)], stdout=subprocess.PIPE, text=True
        ) as proc:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    count, elapsed = line.split()
                    rows.append(
                        {
                            "copies": int(count),
                            "seconds": float(elapsed),
                            "sensors": sensors.sample(),
                        }
                    )
                if proc.wait() != 0 or len(rows) != seconds:
                    raise ValueError("Copy diagnostic failed or validation incomplete.")
            finally:
                if proc.poll() is None:
                    proc.kill()
    return {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "compiler": (inventory.probe(compiler, "--version").strip() or "unknown").splitlines()[
            -1 if cuda else 0
        ],
        "samples": rows,
        **summarize(rows, mib),
    }


def bandwidth(
    ctx: typer.Context,
    cuda: bool = False,
    seconds: int = typer.Option(30, min=3, max=600),
    mib: int = typer.Option(512, min=64, max=2048),
    threads: int = typer.Option(0, min=0, max=256),
):
    """Run isolated CPU or --cuda streaming copy. MiB is per buffer. Stop inference first."""
    if cuda and threads:
        raise typer.BadParameter("--threads applies to CPU only.")
    workers = (
        0
        if cuda
        else threads
        or (
            len(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else os.cpu_count() or 1
        )
    )
    path = ctx.obj / "diagnostics" / (identifier() + ".json")
    info = {
        "protocol": "stream-copy-v1",
        "backend": "cuda" if cuda else "cpu",
        "workers": workers,
        "buffer_mib": mib,
        "warmup_windows": 2,
        "created": utc(),
        "machine": inventory.machine(),
    }
    try:
        info.update(measure(cuda, seconds, mib, workers))
        info["ended"] = utc()
        history.atomic(path, json.dumps(info, indent=2) + "\n", create=True)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        typer.echo(f"Bandwidth check failed: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(
        f"{info['backend']} sustained {info['sustained_gb_s']:.2f} GB/s, windows {info['min_gb_s']:.2f}–{info['max_gb_s']:.2f} GB/s"
    )
    typer.echo(str(path))
