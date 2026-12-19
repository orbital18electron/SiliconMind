"""Paired GASA comparison on fresh synthetic cases and optional external designs."""

import csv
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from .classical import ALGORITHMS, solve
from .gasa import VARIANTS, load_guide, optimize
from .generate import MODES, generate
from .model import Circuit
from .netlist import digest
from .objective import DEFAULT, Grid, Weights, check_weights, score
from .placement import validate

METHODS = ALGORITHMS + VARIANTS


def cases(sizes: tuple[int, ...], trials: int, external: tuple[Path, ...]):
    for trial in range(trials):
        for n in sizes:
            for mode in MODES:
                yield (
                    f"{mode}-{n}-{1001 + trial}",
                    71 + trial,
                    generate(n, mode, 1001 + trial),
                )
        for i, path in enumerate(external):
            yield f"external-{i}", 71 + trial, Circuit.load(path)


def experiment(
    output: Path,
    checkpoint: Path,
    sizes: tuple[int, ...] = (24, 64, 100),
    trials: int = 3,
    external: tuple[Path, ...] = (),
    weights: Weights = DEFAULT,
) -> None:
    check_weights(weights)
    if trials < 1 or not sizes or min(sizes) < 2 or len(set(sizes)) != len(sizes):
        raise ValueError("Need positive trials and unique sizes >=2")
    guide = load_guide(checkpoint)
    output.mkdir(parents=True, exist_ok=False)
    settings = {
        "checkpoint": digest(checkpoint),
        "sizes": sizes,
        "trials": trials,
        "weights": weights,
        "external": [digest(p) for p in external],
        "methods": METHODS,
    }
    (output / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    paired = []
    fields = [
        "case",
        "seed",
        "cells",
        "method",
        "hpwl",
        "congestion",
        "density",
        "score",
        "ms",
        "guided",
        "guided_legal",
        "guided_accepted",
        "error",
    ]
    with (
        (output / "results.csv").open("w", newline="") as stream,
        (output / "traces.jsonl").open("w") as trace,
    ):
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for case, seed, c in cases(sizes, trials, external):
            scores = {}
            reference = None
            for method in METHODS:
                row = {
                    "case": case,
                    "seed": seed,
                    "cells": len(c.macros),
                    "method": method,
                }
                controller = None
                try:
                    start = perf_counter()
                    if method in VARIANTS:
                        result, controller = optimize(c, seed, guide, weights, method)
                    else:
                        result = solve(c, seed, method, weights)
                    row["ms"] = (perf_counter() - start) * 1000
                    validate(result)
                    metrics = Grid(result).metrics()
                    row.update(metrics._asdict())
                    if method == "random":
                        reference = metrics
                    if reference:
                        row["score"] = scores[method] = score(
                            metrics, reference, weights
                        )
                    if controller:
                        for key in ("guided", "guided_legal", "guided_accepted"):
                            row[key] = getattr(controller, key)
                        trace.write(
                            json.dumps(
                                {
                                    "case": case,
                                    "seed": seed,
                                    "method": method,
                                    "history": controller.history,
                                }
                            )
                            + "\n"
                        )
                except ValueError as exc:
                    row["error"] = str(exc)
                writer.writerow(row)
            stream.flush()
            if len(scores) == len(METHODS):
                paired.append(scores)
    print(f"{len(paired)} complete cases. Lower weighted scores are better.")
    if paired:
        from .plot import plot_gasa

        plot_gasa(paired, output / "paired.png")
        print(f"GASA median {median(s['gasa'] for s in paired):.4f}")
        for method in METHODS[:-1]:
            changes = [
                100 * (s["gasa"] / s[method] - 1) for s in paired if s[method] > 0
            ]
            delta = f"{median(changes):+.2f}%" if changes else "n/a"
            wins = sum(s["gasa"] < s[method] for s in paired)
            print(
                f"{method:14} median {median(s[method] for s in paired):.4f} | paired change {delta} | GASA wins {wins}/{len(paired)}"
            )
