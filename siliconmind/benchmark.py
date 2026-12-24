"""Pair every method on the same generated circuit and placement seed."""

import csv
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from .classical import ALGORITHMS, solve
from .generate import MODES, generate
from .objective import DEFAULT, Grid, Metrics, Weights, check_weights, score
from .placement import validate


def benchmark(
    path: Path,
    sizes: tuple[int, ...] = (24, 64, 100),
    trials: int = 10,
    weights: Weights = DEFAULT,
) -> None:
    check_weights(weights)
    if trials < 1 or not sizes or min(sizes) < 2:
        raise ValueError("Provide sizes >=2 and a positive trial count")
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
                "congestion",
                "density",
                "score",
                "hpwl_weight",
                "congestion_weight",
                "density_weight",
            ]
        )
        for mode in MODES:
            for n in sizes:
                for trial in range(trials):
                    circuit = generate(n, mode, 7 + trial)
                    results: dict[str, Metrics] = {}
                    for algorithm in ALGORITHMS:
                        prefix = [mode, n, 7 + trial, 42 + trial, algorithm]
                        start = perf_counter_ns()
                        try:
                            result = solve(circuit, 42 + trial, algorithm, weights)
                            elapsed = (perf_counter_ns() - start) / 1e6
                            validate(result)
                            values = Grid(result).metrics()
                        except ValueError as exc:
                            writer.writerow(
                                [*prefix, "", "", str(exc), "", "", "", *weights]
                            )
                            continue
                        results[algorithm] = values
                        times[algorithm].append(elapsed)
                        objective = (
                            score(values, results["random"], weights)
                            if "random" in results
                            else ""
                        )
                        writer.writerow(
                            [
                                *prefix,
                                values.hpwl,
                                elapsed,
                                "",
                                values.congestion,
                                values.density,
                                objective,
                                *weights,
                            ]
                        )
                    if len(results) == len(ALGORITHMS):
                        for a, v in results.items():
                            paired[a].append((*v, score(v, results["random"], weights)))
    total = len(sizes) * len(MODES) * trials
    print(
        f"Medians on {len(paired['random'])} complete cases | solve time on legal runs"
    )
    print("Algorithm    Legal       HPWL  Congestion  Density RMS  Score   Time")
    for a in ALGORITHMS:
        runtime = f"{median(times[a]):.3f} ms" if times[a] else "n/a"
        summary = "n/a"
        if paired[a]:
            h, c, d, s = map(median, zip(*paired[a], strict=True))
            summary = f"{h:9g} {c:10.4f} {d:11.2%} {s:7.4f}"
        print(f"{a:12} {len(times[a])}/{total} {summary} {runtime}")

    if paired["multi"]:
        print("Median paired change from each baseline to multi (negative is lower)")
        for a in ALGORITHMS:
            if a == "multi":
                continue
            cases = list(zip(paired["multi"], paired[a], strict=True))
            changes = []
            for i, label in enumerate(("HPWL", "hotspots", "imbalance", "score")):
                ratios = [
                    100 * (candidate[i] / base[i] - 1)
                    for candidate, base in cases
                    if base[i] > 0
                ]
                value = f"{median(ratios):+.2f}%" if ratios else "n/a"
                changes.append(f"{label} {value}")
            wins = sum(candidate[-1] < base[-1] for candidate, base in cases)
            print(f"{a:12} {' | '.join(changes)} | lower score {wins}/{len(cases)}")
