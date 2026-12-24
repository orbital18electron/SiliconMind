"""Held-out timing solver selection with an independently routed check."""

import json
import math
from pathlib import Path
from statistics import fmean

from . import closure, directed, scale
from .netlist import digest

METHODS = ("timing-sa", "repair-hybrid", "rank-sage", "residual-sage")
BASE = METHODS[0]


def check_split(designs, seeds, prior):
    if len(designs) < 2 or len(set(designs.values())) != len(designs):
        raise ValueError("Expected distinct validation designs")
    if (
        len(set(seeds)) != len(seeds)
        or len(seeds) < 5
        or set(seeds) & set(prior["seeds"])
    ):
        raise ValueError("Expected at least five fresh, distinct seeds")
    for source in (prior["designs"], prior["training_designs"]):
        if set(designs) & set(source) or set(designs.values()) & set(source.values()):
            raise ValueError("Validation overlaps training or prior evaluation")


def checks(rows, field):
    return {
        "setup_ps": 1000 * fmean(r["setup_ns"] for r in rows),
        "hold_pass": sum(r["hold_ns"] >= 0 for r in rows),
        "closed": sum(
            r["setup_ns"] >= 0 and r["hold_ns"] >= 0 and not r[field] for r in rows
        ),
        "violations": sum(r[field] for r in rows),
    }


def decide(data, detail):
    """Apply the same safety and quality tests to every challenger."""
    cfg = data["budgets"][0]
    designs, seeds = cfg["designs"], cfg["seeds"]
    longest = data["seconds"][-1]
    seed = seeds[0]
    stages = []
    for t in data["seconds"]:
        group = [r for r in data["rows"] if r["budget_s"] == t]
        stages.append((t, group, seeds, "overflow"))
    selected = {r["folder"]: r for r in stages[-1][1] if r["seed"] == seed}
    if len(detail) != len(selected) or {r["folder"] for r in detail} != set(selected):
        raise ValueError("Expected complete extracted validation for the first seed")
    for r in detail:
        parent = selected[r["folder"]]
        if (
            any(r[k] != parent[k] for k in ("design", "seed", "method"))
            or any(r["global_" + k] != parent[k] for k in ("setup_ns", "hold_ns"))
            or r["extracted"] <= 0
        ):
            raise ValueError("Mismatched extracted placement")
    stages.append((longest, detail, [seed], "drc"))
    candidates = {m: [] for m in METHODS[1:]}
    for t, rows, starts, field in stages:
        if any(
            "error" in r
            or not all(math.isfinite(r[k]) for k in ("setup_ns", "hold_ns", field))
            or r[field] < 0
            for r in rows
        ):
            raise ValueError("Invalid timing or routing measurement")
        index = {(r["design"], r["seed"], r["method"]): r for r in rows}
        reference = checks([r for r in rows if r["method"] == BASE], field)
        for method, records in candidates.items():
            metrics = checks([r for r in rows if r["method"] == method], field)
            groups = [
                [
                    1000
                    * (index[d, s, method]["setup_ns"] - index[d, s, BASE]["setup_ns"])
                    for s in starts
                ]
                for d in designs
            ]
            gains = {d: fmean(v) for d, v in zip(designs, groups, strict=True)}
            tests = {
                "hold": metrics["hold_pass"] >= reference["hold_pass"],
                "closure": metrics["closed"] >= reference["closed"],
                field: metrics["violations"] <= reference["violations"],
            }
            record = {
                "seconds": t,
                "stage": field,
                "metrics": metrics,
                "baseline": reference,
                "by_design_ps": gains,
                "gain_ps": fmean(gains.values()),
                "tests": tests,
            }
            if field == "overflow":
                effect = directed.paired_effect(groups)
                record["interval_ps"] = effect["interval_ps"]
                tests["interval"] = effect["interval_ps"][0] > 0
                tests["majority"] = (
                    sum(x > 0 for x in gains.values()) > len(designs) / 2
                )
            else:
                tests["extracted_gain"] = record["gain_ps"] > 0
            records.append(record)
    eligible = [
        m
        for m, records in candidates.items()
        if all(all(r["tests"].values()) for r in records)
    ]
    winner = max(
        eligible,
        key=lambda m: fmean(r["gain_ps"] for r in candidates[m][:-1]),
        default=BASE,
    )
    return {
        "default": winner,
        "eligible": eligible,
        "candidates": candidates,
        "detail_seed": seed,
        "detail_seconds": longest,
    }


def report(output, prior):
    data = scale.read_studies(output, METHODS)
    cfg = data["budgets"][0]
    old = json.loads((prior / "summary.json").read_text())["budgets"][0]
    check_split(cfg["designs"], cfg["seeds"], old)
    if (
        any(
            cfg[k] != old[k]
            for k in (
                "flow",
                "closure",
                "training",
                "platform",
                "version",
                "clock_ns",
                "setup_margin_ns",
                "hold_guard_ns",
            )
        )
        or set(cfg["model_hashes"]) != {"repair", "rank", "residual"}
        or any(old["model_hashes"].get(k) != v for k, v in cfg["model_hashes"].items())
    ):
        raise ValueError("Models or flow differ from prior evaluation")
    path = output / str(float(data["seconds"][-1])) / "detail.json"
    detail = json.loads(path.read_text())
    if detail["flow"] != digest(closure.EXTRACT):
        raise ValueError("Unexpected detailed routing flow")
    data["selection"] = decide(data, detail["rows"])
    data["detail"] = detail
    data["prior_sha256"] = digest(prior / "summary.json")
    scale.write_report(output, data)
    print("Recommended timing solver", data["selection"]["default"])


def benchmark(output, prior, seconds, design, seeds, **kwargs):
    old = json.loads((prior / "summary.json").read_text())["budgets"][0]
    check_split({d: digest(Path(f)) for d, f in design}, seeds, old)
    times = scale.initialize(output, seconds)
    for t in times:
        directed.benchmark(
            output / str(float(t)),
            design=design,
            seeds=seeds,
            seconds=t,
            residual_mode=True,
            **kwargs,
        )
    closure.detail(
        output / str(float(times[-1])),
        [(d, str(seeds[0])) for d, _ in design],
        kwargs["binary"],
        kwargs["platform"],
        kwargs["jobs"],
    )
    report(output, prior)


# The release default is explicit. Local experiments never silently change it.
DEFAULT = BASE


def _prepare_hybrid(algorithm, models, platform, module, start):
    import torch

    from . import hybrid, move_rank, repair_model, residual
    from .directed_sage import library, topology
    from .openroad import PLATFORM, verilog

    torch.set_num_threads(1)
    cfg = json.loads((models / "settings.json").read_text())
    if (
        cfg["platform"] != {n: digest(platform / n) for n in PLATFORM}
        or cfg["clock_ns"] != 1
    ):
        raise ValueError("Checkpoint platform or clock differs")
    topo = topology(verilog(module, start)[0], start, library(platform / PLATFORM[2]))

    def load(name, cls):
        file = models / (name + ".json")
        if digest(file) != cfg["model_hashes"].get(name):
            raise ValueError(f"Mismatched {name} weights")
        model = cls()
        model.load_state_dict(
            {k: torch.tensor(v) for k, v in json.loads(file.read_text()).items()}
        )
        return model.eval()

    guide = load("repair", repair_model.RepairSAGE)
    if algorithm == "rank-sage":
        rank = load("rank", move_rank.MoveRank)
    elif algorithm == "residual-sage":
        correction = load("residual", residual.Residual)

    def search(target, seed, sta, budget):
        learned = repair_model.infer(guide, start, topo)[0]
        ranker = None
        if algorithm == "rank-sage":
            ranker = move_rank.predictor(rank, start, topo)
        elif algorithm == "residual-sage":
            ranker = residual.Predictor(correction, start, topo)
        return hybrid.search(
            target, seed, hybrid.priorities(start, sta, learned), budget, ranker=ranker
        )

    return search


def place_timing(
    source, output, top, seed, seconds, algorithm, models, platform, binary
):
    """Use the same common estimate and seeded start as the validation runs."""
    from dataclasses import replace
    from time import perf_counter

    from .classical import Budget
    from .efficient import efficient
    from .netlist import parse_yosys
    from .openroad import PLATFORM, emit, route
    from .placement import validate
    from .timing import path_weights, weighted

    if not math.isfinite(seconds) or seconds <= 0 or algorithm not in METHODS:
        raise ValueError("Invalid placement budget or algorithm")
    c, meta = parse_yosys(source, platform / PLATFORM[1], top)
    module = json.loads(source.read_text())["modules"][top]
    start = directed.initial(c, seed)
    search = (
        None
        if algorithm == BASE
        else _prepare_hybrid(algorithm, models, platform, module, start)
    )
    output.mkdir(parents=True)
    home = output / "estimate"
    home.mkdir()
    emit(home, module, directed.initial(c, 901), 1.0)
    route(str(binary.absolute()), platform, home, "estimate")
    sta = path_weights((home / "critical.rpt").read_text(), meta["signal_bit_ids"])
    budget = Budget(perf_counter(), seconds)
    target = weighted(start, sta)
    if search is None:
        placed, _ = efficient(target, seed, None, budget=budget, warm_start=True)
    else:
        placed, _ = search(target, seed, sta, budget)
    elapsed = perf_counter() - budget.start
    if not budget.attempts:
        raise ValueError("Increase placement budget")
    placed = replace(placed, nets=c.nets)
    validate(placed)
    placed.save(output / "placement.json")
    emit(output, module, placed, 1.0)
    record = {
        "method": algorithm,
        "seed": seed,
        "seconds": seconds,
        "elapsed_s": elapsed,
        "attempts": budget.attempts,
        "design": top,
        "source_sha256": digest(source),
        "clock_ns": 1.0,
        "estimate_seed": 901,
    }
    (output / "settings.json").write_text(json.dumps(record, indent=2))
    print(algorithm, budget.attempts, "attempts", output / "placement.json")
