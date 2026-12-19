"""Paired experiments isolating learned targets from proposal mechanics."""

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from math import cos, hypot, sin, tau
from pathlib import Path
from random import Random
from time import perf_counter

from .classical import STEPS_PER_MACRO, Budget, solve
from .gasa import optimize
from .generate import MODES, generate
from .model import Circuit
from .moves import ranked
from .netlist import digest
from .objective import Grid, score
from .placement import place, validate
from .refresh import Predictor, improved, load_ensemble
from .study import FIELDS

QUALITY_METHODS = (
    "gasa-063",
    "full",
    "adaptive-sa",
    "weighted-sa",
    "multi",
    "first",
    "local",
    "exact",
)
TIMED = ("adaptive-sa", "random-6", "full")
METHODS = TIMED + (
    "random-1",
    "single-open",
    "ensemble-open",
    "static",
    "rotated",
    "learned-1",
)


def random_targets(rng: Random) -> Predictor:
    def predict(c):
        return {
            m.name: (
                (rng.uniform(0, c.width - m.width) - m.origin[0]) / c.width,
                (rng.uniform(0, c.height - m.height) - m.origin[1]) / c.height,
                1.0,
            )
            for m in c.macros
        }

    return predict


def rotate(predict: Predictor, rng: Random) -> Predictor:
    def rotated(c):
        result = {}
        for name, (dx, dy, trust) in predict(c).items():
            a = rng.random() * tau
            length = hypot(dx, dy)
            result[name] = (length * cos(a), length * sin(a), trust)
        return result

    return rotated


def run(c, seed, method, ensemble, single, budget=None):
    if method == "adaptive-sa":
        return optimize(c, seed, None, variant=method, budget=budget)
    if method not in METHODS:
        raise ValueError("Unknown ablation")
    rng = Random(seed + 4)
    predictor = ensemble
    if method.startswith("random-"):
        predictor = random_targets(rng)
    elif method == "rotated":
        predictor = rotate(ensemble, rng)
    elif method == "single-open":
        predictor = single
    return improved(
        c,
        seed,
        predictor,
        budget=budget,
        probe_limit=1 if method.endswith("-1") else 6,
        static=method == "static",
        gate=not method.endswith("-open"),
    )


def initialize(path, warm, quality=None):
    global ensemble, single, models
    ensemble = load_ensemble(path)
    ensemble(warm)
    models = {}
    if quality is None:
        single = load_ensemble(path, single=True)
        single(warm)
    else:
        from .quality import load_quality, predictor

        models = {
            "gasa-063": load_quality(quality[0]),
            "local": load_quality(quality[1], local=True),
        }
        for model in models.values():
            predictor(model, warm)(warm.macros[0].name, [[0.0] * 14])
        single = None


def paired(job):
    name, c, seed, timed = job
    ref = Grid(place(c, seed)).metrics()
    methods = list(QUALITY_METHODS if models else (TIMED if timed else METHODS))
    Random(seed).shuffle(methods)
    n = len(c.macros)
    rows = []
    for method in methods:
        start = perf_counter()
        budget = Budget(start, 0.003 * n) if timed else None
        if method in ("local", "gasa-063", "first", "exact"):
            result, control = ranked(c, seed, models.get(method), method, budget=budget)
        elif method == "multi":
            result, control = solve(c, seed, method, budget=budget), None
        elif method == "weighted-sa":
            result, control = optimize(c, seed, None, variant=method, budget=budget)
        else:
            result, control = run(c, seed, method, ensemble, single, budget)
        ms = (perf_counter() - start) * 1000
        validate(result)
        metrics = Grid(result).metrics()
        row = dict(
            case=name,
            seed=seed,
            method=method,
            cells=n,
            ms=ms,
            regime="time" if timed else "steps",
            attempts=budget.attempts if timed else n * STEPS_PER_MACRO,
            budget_ms=3 * n if timed else None,
            score=score(metrics, ref),
            **metrics._asdict(),
        )
        for key in (
            "guided",
            "guided_legal",
            "guided_accepted",
            "probes",
            "skipped",
            "fallbacks",
            "refreshes",
        ):
            row[key] = getattr(control, key, 0)
        if models:
            row["alternatives"] = getattr(control, "alternatives", 0)
        rows.append(row)
    return rows


def ablate(
    output: Path,
    path: Path,
    external=(),
    sizes=(16, 32, 64, 112),
    trials=4,
    starts=3,
    workers=1,
    timed=False,
    *,
    quality=None,
):
    if (
        not sizes
        or min(sizes) < 2
        or len(set(sizes)) != len(sizes)
        or min(trials, starts, workers) < 1
    ):
        raise ValueError(
            "Expected unique sizes >=2 and positive trials, starts and workers"
        )
    if timed and workers != 1:
        raise ValueError("Run timed experiments serially")
    designs = []
    for n in sizes:
        for mode in MODES:
            for _ in range(trials):
                seed = (63001 if quality else 61001) + len(designs)
                designs.append((f"{mode}-{n}-{seed}", generate(n, mode, seed)))
    designs.extend((f"external-{i}", Circuit.load(p)) for i, p in enumerate(external))
    if len({(c.width, c.height, c.macros, c.nets) for _, c in designs}) != len(designs):
        raise ValueError("Duplicate study circuits")
    jobs = [
        (name, c, 901 + i + j * len(designs), timed)
        for j in range(starts)
        for i, (name, c) in enumerate(designs)
    ]
    output.mkdir(parents=True, exist_ok=False)
    settings = {
        "ensemble": digest(path),
        "external": [(p.parent.name, digest(p)) for p in external],
        "trials": trials,
        "starts": starts,
        "sizes": sizes,
        "workers": workers,
        "timed": timed,
        "methods": TIMED if timed else METHODS,
    }
    if quality:
        settings.update(
            quality=digest(quality[0]),
            local=digest(quality[1]),
            methods=QUALITY_METHODS,
        )
    (output / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    args = (path, place(designs[0][1], 901), quality)
    with (output / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=FIELDS + (["alternatives"] if quality else [])
        )
        writer.writeheader()
        if workers == 1:
            initialize(*args)
            for job in jobs:
                writer.writerows(paired(job))
                f.flush()
        else:
            with ProcessPoolExecutor(
                workers, initializer=initialize, initargs=args
            ) as pool:
                for rows in pool.map(paired, jobs):
                    writer.writerows(rows)
                    f.flush()
    from .ablation_report import summarize

    summarize(output)
