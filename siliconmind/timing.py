"""Matched wall-clock placement trials with pre-route criticality and extracted STA."""

import csv
import json
import math
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from platform import machine
from random import Random
from time import perf_counter

from .classical import Budget, refine
from .efficient import efficient
from .model import Circuit
from .netlist import digest, parse_yosys
from .objective import DEFAULT, Grid
from .openroad import PLATFORM, SCRIPT, emit, route
from .placement import place

LABELS = {
    "multi": "Multi-objective greedy",
    "indexed-sa": "Indexed SA",
    "timing-sa": "Timing SA",
    "timing-gasa": "Timing GASA",
    "sage-sa": "SAGE criticality + SA",
}
REPAIR = ("timing-sa", "timing-gasa")


def path_weights(report, ids):
    """Favor nets on the worst distinct endpoint paths, discounting by rank."""
    importance = {}
    paths = report.split("Startpoint:")[1:]
    for rank, path in enumerate(paths):
        for bit in re.findall(
            r"\b[np](\d+) \(net\)", path.split("data arrival time")[0]
        ):
            importance.setdefault(int(bit), 1 / math.sqrt(1 + rank))
    scores = [importance.get(i, 0) for i in ids]
    if not any(scores):
        raise ValueError("No estimated setup paths mapped to signal bits")
    return scores


def weighted(c, scores):
    return replace(
        c,
        nets=tuple(
            replace(net, weight=net.weight * (1 + 3 * s))
            for net, s in zip(c.nets, scores, strict=True)
        ),
    )


def critical_cells(report, n):
    path = report.split("data arrival time", 1)[0]
    cells = {int(i) for i in re.findall(r"\bu(\d+)/(?!CK\b)\w+", path)}
    if not cells or max(cells) >= n:
        raise ValueError("Invalid setup path cell aliases")
    return [int(i in cells) for i in range(n)]


def fit(root, designs, out):
    """Binary cell classifier supervised only by previous extracted setup paths."""
    import torch

    from .sage import GraphSAGE, batch, graph

    summary = json.loads((root / "summary.json").read_text())
    train = summary["settings"]["designs"]
    if not summary["rows"]:
        raise ValueError("Empty training study")
    if set(train) & set(designs) or set(train.values()) & set(designs.values()):
        raise ValueError("Benchmark designs must be separate from training designs")
    graphs = []
    labels = []
    for row in summary["rows"]:
        folder = (root / row["folder"]).resolve()
        if folder.parent != root.resolve() or row["design"] not in train:
            raise ValueError("Invalid training row")
        c = Circuit.load(folder / "placement.json")
        graphs.append(graph(c))
        labels.extend(critical_cells((folder / "setup.rpt").read_text(), len(c.macros)))
    if sum(labels) in (0, len(labels)):
        raise ValueError("Criticality training requires both classes")
    torch.manual_seed(42)
    g = batch(graphs)
    y = torch.tensor(labels)
    model = GraphSAGE()
    opt = torch.optim.Adam(model.parameters(), lr=0.01)
    weights = torch.tensor([1.0, (len(labels) - sum(labels)) / sum(labels)])
    for _ in range(60):
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(model(g), y, weight=weights)
        loss.backward()
        opt.step()
    data = {
        "train": train,
        "examples": len(graphs),
        "positive": sum(labels),
        "cells": len(labels),
        "weights": {k: v.tolist() for k, v in model.state_dict().items()},
    }
    (out / "criticality.json").write_text(json.dumps(data))
    return model.eval()


def predicted(c, model):
    import torch

    from .sage import graph

    with torch.inference_mode():
        values = model(graph(c)).softmax(1)[:, 1].tolist()
    cells = {m.name: v for m, v in zip(c.macros, values, strict=True)}
    return [sum(cells[p.macro] for p in net.pins) / len(net.pins) for net in c.nets]


def solve(c, seed, method, scores, quality, classifier, seconds):
    budget = Budget(perf_counter(), seconds)
    if method == "multi":
        result = refine(place(c, seed), seed + 1, False, weights=DEFAULT, budget=budget)
    else:
        target = c
        if method == "sage-sa":
            target = weighted(c, predicted(place(c, seed), classifier))
        elif method in REPAIR:
            target = weighted(c, scores)
        elif method != "indexed-sa":
            raise ValueError("Unknown timing solver")
        result, _ = efficient(
            target, seed, quality if method == "timing-gasa" else None, budget=budget
        )
    elapsed = perf_counter() - budget.start
    if not budget.attempts:
        raise ValueError("Increase --seconds to allow placement attempts")
    return replace(result, nets=c.nets), elapsed, budget.attempts


def study(
    output,
    design,
    binary,
    platform,
    quality,
    training,
    seeds,
    seconds,
    jobs,
    repair,
    period,
):
    from .quality import load_quality

    if (
        not all(math.isfinite(v) and v > 0 for v in (seconds, period))
        or not design
        or not seeds
        or jobs < 1
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("Expected positive budget, period and jobs and unique seeds")
    exe = shutil.which(binary)
    if not exe:
        raise ValueError("OpenROAD binary not found")
    exe = str(Path(exe).absolute())
    inputs = {}
    for name, file in design:
        if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", name) or name in inputs:
            raise ValueError("Expected unique top names")
        inputs[name] = Path(file)
    labels = LABELS.copy()
    if repair:
        labels.update({k + "-repair": LABELS[k] + " + repair" for k in REPAIR})
    config = {
        "version": subprocess.check_output([exe, "-version"], text=True).strip(),
        "machine": machine(),
        "seconds": seconds,
        "seeds": seeds,
        "methods": list(labels),
        "labels": labels,
        "period_ns": period,
        "jobs": jobs,
        "threads": 1,
        "designs": {n: digest(p) for n, p in inputs.items()},
        "platform": {f: digest(platform / f) for f in PLATFORM},
        "flow": digest(SCRIPT),
        "quality": digest(quality),
        "training": digest(training / "summary.json"),
        "estimate_seed": 901,
        "estimate_seconds": {},
    }
    output.mkdir(parents=True)
    model = load_quality(quality)
    classifier = fit(training, config["designs"], output)
    config["classifier"] = digest(output / "criticality.json")
    tasks = []
    for name, path in inputs.items():
        c, meta = parse_yosys(path, platform / PLATFORM[1], name)
        module = json.loads(path.read_text())["modules"][name]
        home = output / (name + "-estimate")
        home.mkdir()
        start = perf_counter()
        emit(home, module, place(c, 901), period)
        route(exe, platform, home, "estimate")
        scores = path_weights(
            (home / "critical.rpt").read_text(), meta["signal_bit_ids"]
        )
        config["estimate_seconds"][name] = perf_counter() - start
        (home / "scores.json").write_text(
            json.dumps(dict(zip(meta["signal_bit_ids"], scores, strict=True)))
        )
        # Initialize native inference kernels before any measured run.
        from .quality import batch_predictor

        batch_predictor(model, place(c, 901))
        for seed in seeds:
            methods = list(LABELS)
            Random(seed).shuffle(methods)
            for method in methods:
                placed, elapsed, steps = solve(
                    c, seed, method, scores, model, classifier, seconds
                )
                print(name, seed, method, round(elapsed, 3), steps, flush=True)
                for fixed in [False, True] if repair and method in REPAIR else [False]:
                    key = method + ("-repair" if fixed else "")
                    folder = output / f"{name}-{seed}-{key}"
                    folder.mkdir()
                    placed.save(folder / "placement.json")
                    emit(folder, module, placed, period)
                    tasks.append(
                        {
                            "design": name,
                            "seed": seed,
                            "method": key,
                            "cells": len(c.macros),
                            "hpwl_um": Grid(placed).metrics().hpwl / 1000,
                            "elapsed_s": elapsed,
                            "attempts": steps,
                            "folder": folder.name,
                            "repair": fixed,
                        }
                    )
    (output / "settings.json").write_text(json.dumps(config, indent=2))
    # Keep routing completely outside timed search, including background workers.
    with ThreadPoolExecutor(jobs) as pool:
        futures = {
            pool.submit(
                route,
                exe,
                platform,
                output / r["folder"],
                "repair" if r["repair"] else "route",
            ): r
            for r in tasks
        }
        for future in as_completed(futures):
            row = futures[future]
            try:
                row.update(future.result())
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                row["error"] = str(exc)
            print(row["folder"], row.get("error", row.get("setup_ns")), flush=True)
            (output / row["folder"] / "metrics.json").write_text(
                json.dumps(row, indent=2)
            )
    with (output / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in tasks for k in r))
        )
        writer.writeheader()
        writer.writerows(tasks)
    if any("error" in r for r in tasks):
        raise ValueError("See routing failures in results.csv")
    (output / "summary.json").write_text(
        json.dumps({"settings": config, "rows": tasks}, indent=2)
    )

    report(output)


def compare(rows, candidate, reference):
    """Pair on both keys. Never pool unlike designs or silently drop failed runs."""

    def keyed(method):
        selected = [r for r in rows if r["method"] == method]
        result = {(r["design"], r["seed"]): r for r in selected}
        if (
            not result
            or len(result) != len(selected)
            or any("error" in r for r in selected)
        ):
            raise ValueError(f"Invalid results for {method}")
        return result

    a, b = keyed(candidate), keyed(reference)
    if a.keys() != b.keys():
        raise ValueError("Unmatched benchmark rows")
    changes = {}
    for key in ("setup_ns", "hold_ns", "wire_um", "attempts"):
        values = [
            (a[k][key] - b[k][key]) * 1000
            if key.endswith("_ns")
            else 100 * (a[k][key] / b[k][key] - 1)
            for k in a
        ]
        changes[key.split("_")[0] + ("_ps" if key.endswith("_ns") else "_pct")] = sum(
            values
        ) / len(values)
        if key != "attempts":
            changes[key.split("_")[0] + "_wins"] = sum(
                v < 0 if key == "wire_um" else v > 0 for v in values
            )
    return {"candidate": candidate, "reference": reference, "pairs": len(a), **changes}


def report(output):
    """Write paired effects and out-of-design critical cell ranking diagnostics."""
    import torch

    from .sage import GraphSAGE, graph

    torch.set_num_threads(1)
    summary = json.loads((output / "summary.json").read_text())
    config, rows = summary["settings"], summary["rows"]
    expected = {
        (d, s, m)
        for d in config["designs"]
        for s in config["seeds"]
        for m in config["methods"]
    }
    if (
        len(rows) != len(expected)
        or {(r["design"], r["seed"], r["method"]) for r in rows} != expected
    ):
        raise ValueError("Incomplete design, seed or method coverage")
    contrasts = [
        ("timing-sa", "indexed-sa"),
        ("timing-gasa", "timing-sa"),
        ("timing-gasa", "indexed-sa"),
        ("sage-sa", "indexed-sa"),
        ("sage-sa", "timing-sa"),
    ]
    if "timing-sa-repair" in config["methods"]:
        contrasts.extend((m + "-repair", m) for m in REPAIR)
        contrasts.append(("timing-gasa-repair", "timing-sa-repair"))
    comparisons = [compare(rows, a, b) for a, b in contrasts]
    net = GraphSAGE()
    model_path = output / "criticality.json"
    if digest(model_path) != config["classifier"]:
        raise ValueError("Classifier fingerprint mismatch")
    params = json.loads(model_path.read_text())["weights"]
    net.load_state_dict({k: torch.tensor(v) for k, v in params.items()})
    ranking = []
    for row in rows:
        if row["method"] != "sage-sa":
            continue
        folder = output / row["folder"]
        initial = place(Circuit.load(folder / "placement.json"), row["seed"])
        with torch.inference_mode():
            probs = net.eval()(graph(initial)).softmax(1)[:, 1]
        actual = critical_cells((folder / "setup.rpt").read_text(), len(initial.macros))
        k = sum(actual)
        hits = sum(actual[i] for i in probs.topk(k).indices.tolist())
        ranking.append(
            {
                "design": row["design"],
                "seed": row["seed"],
                "path_cells": k,
                "hits": hits,
                "recall": hits / k,
                "chance": k / len(actual),
            }
        )
    result = {"comparisons": comparisons, "critical_cells": ranking}
    (output / "paired.json").write_text(json.dumps(result, indent=2) + "\n")
    return result
