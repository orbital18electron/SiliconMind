"""Reproduce both work-limited and wall-clock GASA revision comparisons."""

import csv
import json
from math import isfinite
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from .classical import ALGORITHMS, Budget, solve
from .gasa import load_guide, optimize
from .generate import MODES, generate
from .model import Circuit
from .netlist import digest
from .objective import Grid, score
from .placement import place, validate
from .refresh import improved, load_ensemble

NEW = "gasa-061"
SEARCHES = ("greedy", "anneal", "multi", "weighted-sa", "adaptive-sa", "gasa", NEW)
FIELDS = [
    "case",
    "seed",
    "cells",
    "regime",
    "method",
    "budget_ms",
    "ms",
    "attempts",
    "hpwl",
    "congestion",
    "density",
    "score",
    "guided",
    "guided_legal",
    "guided_accepted",
    "probes",
    "skipped",
    "fallbacks",
    "refreshes",
    "error",
]


def study(
    output: Path,
    checkpoint: Path,
    ensemble: Path,
    external: tuple[Path, ...] = (),
    sizes: tuple[int, ...] = (16, 32, 64, 112),
    trials: int = 4,
    ms_per_cell: float = 3,
) -> None:
    if (
        not isfinite(ms_per_cell)
        or ms_per_cell <= 0
        or trials < 1
        or not sizes
        or min(sizes) < 2
        or len(set(sizes)) != len(sizes)
    ):
        raise ValueError("Expected unique sizes >=2, positive trials and positive time")
    old = load_guide(checkpoint)
    new = load_ensemble(ensemble)
    designs = []
    for n in sizes:
        for mode in MODES:
            for _ in range(trials):
                seed = 61001 + len(designs)
                designs.append((f"{mode}-{n}-{seed}", generate(n, mode, seed)))
    designs.extend((f"external-{i}", Circuit.load(p)) for i, p in enumerate(external))
    fingerprints = [(c.width, c.height, c.macros, c.nets) for _, c in designs]
    if len(set(fingerprints)) != len(designs):
        raise ValueError("Duplicate study circuits")
    warm = place(designs[0][1], 901)
    old(warm)
    new(warm)
    output.mkdir(parents=True, exist_ok=False)
    settings = {
        "checkpoint": digest(checkpoint),
        "ensemble": digest(ensemble),
        "sizes": sizes,
        "trials": trials,
        "ms_per_cell": ms_per_cell,
        "external": [[p.parent.name, digest(p)] for p in external],
    }
    (output / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for index, (name, c) in enumerate(designs):
            seed = 901 + index
            ref = Grid(place(c, seed)).metrics()
            for regime in ("steps", "time"):
                methods = list(SEARCHES)
                if regime == "steps":
                    methods.extend(["random", "bottom-left"])
                Random(seed).shuffle(methods)
                for method in methods:
                    n = len(c.macros)
                    limit = n * ms_per_cell if regime == "time" else None
                    row = {
                        "case": name,
                        "seed": seed,
                        "cells": n,
                        "method": method,
                        "regime": regime,
                        "budget_ms": limit,
                    }
                    control = None
                    try:
                        start = perf_counter()
                        budget = Budget(start, limit / 1000) if limit else None
                        if method == NEW:
                            result, control = improved(c, seed, new, budget=budget)
                        elif method in ALGORITHMS:
                            result = solve(c, seed, method, budget=budget)
                        else:
                            result, control = optimize(
                                c, seed, old, variant=method, budget=budget
                            )
                        row["ms"] = (perf_counter() - start) * 1000
                        row["attempts"] = (
                            budget.attempts
                            if budget
                            else (60 * n if method in SEARCHES else 0)
                        )
                        validate(result)
                        metrics = Grid(result).metrics()
                        row.update(metrics._asdict())
                        row["score"] = score(metrics, ref)
                        if control:
                            for key in (
                                "guided",
                                "guided_legal",
                                "guided_accepted",
                                "probes",
                                "skipped",
                                "fallbacks",
                                "refreshes",
                            ):
                                row[key] = getattr(control, key, None)
                    except ValueError as exc:
                        row["error"] = str(exc)
                    writer.writerow(row)
                stream.flush()
    summarize(output)


def summarize(output: Path) -> None:
    with (output / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    from .plot import plot_revision

    plot_revision(rows, output / "comparison.png")
    report = {}
    for regime in ("steps", "time"):
        methods = SEARCHES + (("random", "bottom-left") if regime == "steps" else ())
        for group in ("synthetic", "external"):
            cases = {}
            for r in rows:
                if (
                    r["regime"] == regime
                    and r["case"].startswith("external-") == (group == "external")
                    and not r["error"]
                ):
                    cases.setdefault(r["case"], {})[r["method"]] = r
            complete = [c for c in cases.values() if all(m in c for m in methods)]
            if not complete:
                continue
            key = f"{regime}-{group}"
            report[key] = {}
            for m in methods:
                changes = [
                    100 * (float(c[NEW]["score"]) / float(c[m]["score"]) - 1)
                    for c in complete
                    if float(c[m]["score"]) > 0
                ]
                row = {
                    field: median(float(c[m][field]) for c in complete)
                    for field in (
                        "score",
                        "ms",
                        "hpwl",
                        "density",
                        "congestion",
                        "attempts",
                    )
                }
                row.update(
                    cases=len(complete),
                    wins=sum(
                        float(c[NEW]["score"]) < float(c[m]["score"]) for c in complete
                    ),
                    change=median(changes) if changes else None,
                )
                report[key][m] = row
            print(key, len(complete), "paired cases", report[key]["gasa"])
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
