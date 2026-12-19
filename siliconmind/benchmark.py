"""Pair every method on the same generated circuit and placement seed."""

import csv
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from .classical import ALGORITHMS, solve
from .generate import MODES, generate
from .placement import hpwl, validate


def benchmark(
    path: Path, sizes: tuple[int, ...] = (24, 64, 100), trials: int = 10
) -> None:
    if trials < 1 or not sizes:
        raise ValueError("Provide sizes and a positive trial count")
    paired = {a: [] for a in ALGORITHMS}
    times = {a: [] for a in ALGORITHMS}
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "mode",
                "macros",
                "circuit_seed",
                "placement_seed",
                "algorithm",
                "hpwl",
                "milliseconds",
                "error",
            ]
        )
        for mode in MODES:
            for n in sizes:
                for trial in range(trials):
                    circuit = generate(n, mode, 7 + trial)
                    scores = {}
                    for algorithm in ALGORITHMS:
                        start = perf_counter_ns()
                        try:
                            result = solve(circuit, 42 + trial, algorithm)
                            elapsed = perf_counter_ns() - start
                            validate(result)
                            score = hpwl(result)
                        except ValueError as exc:
                            writer.writerow(
                                [
                                    mode,
                                    n,
                                    7 + trial,
                                    42 + trial,
                                    algorithm,
                                    "",
                                    "",
                                    str(exc),
                                ]
                            )
                            continue
                        writer.writerow(
                            [
                                mode,
                                n,
                                7 + trial,
                                42 + trial,
                                algorithm,
                                score,
                                elapsed / 1e6,
                                "",
                            ]
                        )
                        times[algorithm].append(elapsed / 1e6)
                        scores[algorithm] = score
                    if len(scores) == len(ALGORITHMS) and scores["random"] > 0:
                        for algorithm, score in scores.items():
                            paired[algorithm].append(
                                100 * (1 - score / scores["random"])
                            )
    total = len(sizes) * len(MODES) * trials
    print(
        f"Median HPWL reduction on {len(paired['random'])} complete cases | median solve time on legal runs"
    )
    for a in ALGORITHMS:
        gain = f"{median(paired[a]):.2f}%" if paired[a] else "n/a"
        runtime = f"{median(times[a]):.3f} ms" if times[a] else "n/a"
        print(f"{a:12} {len(times[a])}/{total} legal | {gain:>8} | {runtime}")
