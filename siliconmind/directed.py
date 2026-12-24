"""Timing-directed GraphSAGE and held-out global-route validation on Nangate45."""

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .netlist import digest
from .openroad import PLATFORM, SCRIPT, route


def training_routes(output, studies, binary, platform, jobs):
    """Re-run older placements under the exact repair and timing protocol used for testing."""
    output.mkdir(parents=True)
    rows = []
    designs = {}
    for study in studies:
        data = json.loads((study / "summary.json").read_text())
        if data["settings"]["period_ns"] != 1:
            raise ValueError("Expected 1 ns training clock")
        for name, h in data["settings"]["designs"].items():
            if name in designs:
                raise ValueError("Duplicate training design")
            designs[name] = h
        for row in data["rows"]:
            if row.get("repair"):
                continue
            folder = output / row["folder"]
            if folder.resolve().parent != output.resolve():
                raise ValueError("Invalid run directory")
            folder.mkdir()
            for f in (
                "geometry.tcl",
                "pins.tcl",
                "origins.txt",
                "chip.v",
                "constraints.sdc",
                "placement.json",
            ):
                shutil.copyfile(study / folder.name / f, folder / f)
            rows.append({"folder": folder.name, "design": row["design"]})
    evaluate(output, rows, binary, platform, jobs)
    config = {
        "designs": designs,
        "flow": digest(SCRIPT),
        "platform": {f: digest(platform / f) for f in PLATFORM},
    }
    (output / "summary.json").write_text(
        json.dumps({"settings": config, "rows": rows}, indent=2)
    )


def evaluate(output, rows, binary, platform, jobs):
    from concurrent.futures import as_completed

    with ThreadPoolExecutor(jobs) as pool:
        tasks = {
            pool.submit(
                route,
                str(Path(binary).absolute()),
                platform,
                output / r["folder"],
                "global_repair",
            ): r
            for r in rows
        }
        for job in as_completed(tasks):
            row = tasks[job]
            try:
                row.update(job.result())
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                row["error"] = str(exc)
            (output / row["folder"] / "metrics.json").write_text(
                json.dumps(row, indent=2)
            )
            print(row["folder"], row.get("error", row.get("setup_ns")), flush=True)
    if any("error" in r for r in rows):
        raise ValueError("Failed global routing. See per-run metrics and logs.")


def initial(c, seed):
    """Seeded DFS on local connections, folded across alternating rows."""
    from dataclasses import replace
    from math import ceil, sqrt
    from random import Random

    rng = Random(seed)
    nodes = {m.name: m for m in c.macros}
    adj = {k: [] for k in nodes}
    for net in c.nets:
        if len(net.pins) > 8:
            continue
        for p in net.pins:
            adj[p.macro].extend(q.macro for q in net.pins if q.macro != p.macro)
    stack = list(nodes)
    rng.shuffle(stack)
    seen = set()
    order = []
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        order.append(nodes[name])
        rng.shuffle(adj[name])
        stack.extend(adj[name])
    h = max(m.height for m in order)
    nrows = ceil(sqrt(sum(m.width for m in order) / h))
    width = sum(m.width for m in order) // nrows + 1
    rows = [[]]
    x = 0
    for m in order:
        if x >= width:
            rows.append([])
            x = 0
        rows[-1].append(m)
        x += m.width
    if len(rows) * h > c.height:
        raise ValueError("Insufficient row height")
    for j, row in enumerate(rows):
        space = c.width - sum(m.width for m in row)
        if space < 0:
            raise ValueError("Insufficient row width")
        x = 0
        for i, m in enumerate(row, 1):
            left = x + space * i // (len(row) + 1)
            nodes[m.name] = replace(
                m,
                x=left if j % 2 == 0 else c.width - left - m.width,
                y=(2 * j + 1) * c.height // (2 * len(rows)) - h // 2,
            )
            x += m.width
    return replace(c, macros=tuple(nodes.values()))


METHODS = {
    "indexed-sa": "Indexed SA",
    "timing-sa": "Timing SA",
    "symmetric": "Undirected SAGE",
    "directed": "Directed SAGE",
    "hybrid": "Directed SAGE + STA",
}


def benchmark(
    output,
    design,
    training,
    platform,
    binary,
    seeds,
    seconds,
    jobs,
    *,
    closure_mode=False,
    repair_mode=False,
    moves=None,
    residual_mode=False,
    trajectories=None,
):
    import gc
    import math
    import re
    from dataclasses import replace
    from random import Random
    from time import perf_counter

    import torch

    from .classical import Budget
    from .directed_sage import infer, library, topology, train
    from .efficient import efficient
    from .netlist import parse_yosys
    from .objective import Grid
    from .openroad import emit, verilog
    from .timing import path_weights, weighted

    if (
        seconds <= 0
        or not math.isfinite(seconds)
        or jobs < 1
        or len(set(seeds)) != len(seeds)
        or not seeds
    ):
        raise ValueError("Invalid budget, jobs or seeds")
    files = {k: Path(v) for k, v in design}
    if (
        not files
        or len(files) != len(design)
        or not all(re.fullmatch(r"[A-Za-z_]\w*", k) for k in files)
    ):
        raise ValueError("Expected unique top names")
    torch.set_num_threads(1)
    binary = Path(binary).absolute()
    data = json.loads((training / "summary.json").read_text())
    old = data["settings"]
    hashes = {n: digest(f) for n, f in files.items()}
    if set(hashes) & set(old["designs"]) or set(hashes.values()) & set(
        old["designs"].values()
    ):
        raise ValueError("Training and benchmark designs overlap")
    if old["flow"] != digest(SCRIPT) or old["platform"] != {
        f: digest(platform / f) for f in PLATFORM
    }:
        raise ValueError("Regenerate training with matching flow and platform")
    if trajectories is not None:
        from . import confidence

        residual_mode = True
    if residual_mode:
        from . import residual

        if moves is None:
            raise ValueError("Residual ranking requires matched move labels")
    if moves is not None:
        from . import move_rank

        repair_mode = True
    margin = 0.0
    if repair_mode:
        from . import hybrid, repair_model

        closure_mode = True
        margin = hybrid.SETUP_MARGIN
    methods = METHODS
    if closure_mode:
        from . import closure, electrical

        if (
            old.get("closure") not in (closure.LEGACY_CLOSE, digest(closure.CLOSE))
            or old.get("setup_margin_ns", 0.0) != margin
        ):
            raise ValueError("Use matching prepare command for matched training labels")
        methods = {k: METHODS[k] for k in ("indexed-sa", "timing-sa", "symmetric")}
        methods["electrical"] = "Electrical SAGE"
    if repair_mode:
        del methods["indexed-sa"]
        methods.update({"targeted-sa": "Targeted SA", "repair-hybrid": "Repair hybrid"})
    if moves is not None:
        methods = {k: methods[k] for k in ("timing-sa", "repair-hybrid")}
        methods["rank-sage"] = "MoveRank SAGE"
        if residual_mode:
            methods["residual-sage"] = "Residual SAGE"
        if trajectories is not None:
            methods["live-sage"] = "Live SAGE"
    output.mkdir(parents=True)
    config = {
        "designs": hashes,
        "training": digest(training / "summary.json"),
        "flow": digest(SCRIPT),
        "version": subprocess.check_output([binary, "-version"], text=True).strip(),
        "seconds": seconds,
        "seeds": seeds,
        "labels": methods,
        "jobs": jobs,
        "estimate_seconds": {},
        "retry_blocks": [],
        "training_designs": old["designs"],
        "platform": old["platform"],
        "training_samples": len(data["rows"]),
        "clock_ns": 1.0,
        "stage": "global_repair",
        "estimate_seed": 901,
        "model_hashes": {},
    }
    lib = library(platform / PLATFORM[2])
    models = {}
    if closure_mode:
        config.update(closure=digest(closure.CLOSE), stage="post_global_repair")
    if closure_mode and moves is None:
        arcs = electrical.tables(platform / PLATFORM[2])
    for k in (
        ()
        if moves is not None
        else ("symmetric", "electrical" if closure_mode else "directed")
    ):
        model = (
            electrical.train(training, data["rows"], lib, arcs)
            if k == "electrical"
            else train(training, data["rows"], lib, k == "directed")
        )
        models[k] = model
        (output / (k + ".json")).write_text(
            json.dumps({n: v.tolist() for n, v in model.state_dict().items()})
        )
        config["model_hashes"][k] = digest(output / (k + ".json"))
    if repair_mode:
        config.update(
            setup_margin_ns=margin,
            hold_guard_ns=hybrid.HOLD_MARGIN,
            repair_seed=93,
            training_median_ns=hybrid.training_medians(data["rows"]),
        )
        guide = repair_model.train(training, data["rows"], lib)
        checkpoint = output / "repair.json"
        checkpoint.write_text(
            json.dumps({n: v.tolist() for n, v in guide.state_dict().items()})
        )
        config["model_hashes"]["repair"] = digest(checkpoint)
    if moves is not None:
        if residual_mode:
            rank_model, config["ranking"], correction = move_rank.train(
                moves, training, lib, config, with_residual=True
            )
            checkpoint = output / "residual.json"
            checkpoint.write_text(
                json.dumps({n: v.tolist() for n, v in correction.state_dict().items()})
            )
            config["model_hashes"]["residual"] = digest(checkpoint)
        else:
            rank_model, config["ranking"] = move_rank.train(
                moves, training, lib, config
            )
        checkpoint = output / "rank.json"
        checkpoint.write_text(
            json.dumps({n: v.tolist() for n, v in rank_model.state_dict().items()})
        )
        config["model_hashes"]["rank"] = digest(checkpoint)
    if trajectories is not None:
        live_model, config["live"] = confidence.train(trajectories, lib, config)
        checkpoint = output / "live.json"
        checkpoint.write_text(
            json.dumps({n: v.tolist() for n, v in live_model.state_dict().items()})
        )
        config["model_hashes"]["live"] = digest(checkpoint)
    tasks = []
    for name, path in files.items():
        c, meta = parse_yosys(path, platform / PLATFORM[1], name)
        module = json.loads(path.read_text())["modules"][name]
        topo = topology(verilog(module, c)[0], c, lib)
        home = output / (name + "-estimate")
        home.mkdir()
        t = perf_counter()
        start = initial(c, 901)
        emit(home, module, start, 1.0)
        route(str(binary), platform, home, "estimate")
        sta = path_weights((home / "critical.rpt").read_text(), meta["signal_bit_ids"])
        config["estimate_seconds"][name] = perf_counter() - t
        signal_graph = None
        if closure_mode and moves is None:
            signal_graph = electrical.graph(
                c,
                (home / "chip.v").read_text(),
                (home / "pins.tcl").read_text(),
                lib,
                arcs,
            )

        def predict(key, layout, topo=topo, signal=signal_graph):
            if key == "electrical":
                return electrical.infer(models[key], layout, signal)
            return infer(models[key], layout, topo)

        for key in models:
            predict(key, start)
        if repair_mode:
            repair_model.infer(guide, start, topo)
        if moves is not None:
            move_rank.predictor(rank_model, start, topo)
        if residual_mode:
            residual.Predictor(correction, start, topo)
        if trajectories is not None:
            confidence.LivePredictor(live_model, start, topo)
        for seed in seeds:
            start = initial(c, seed)
            order = list(methods)
            Random(seed).shuffle(order)
            # Repeat a complete matched block if the scheduler interrupts a trial.
            for _attempt in range(3):
                completed = []
                for method in order:
                    gc.collect()
                    budget = Budget(perf_counter(), seconds)
                    target = start
                    if method in (
                        "timing-sa",
                        "repair-hybrid",
                        "targeted-sa",
                        "rank-sage",
                        "residual-sage",
                        "live-sage",
                    ):
                        target = weighted(start, sta)
                    elif method != "indexed-sa":
                        scores, _ = predict(
                            "directed" if method == "hybrid" else method, start
                        )
                        if method == "hybrid":
                            scores = [
                                (a + b) / 2 for a, b in zip(sta, scores, strict=True)
                            ]
                        target = weighted(start, scores)
                    if method in (
                        "repair-hybrid",
                        "targeted-sa",
                        "rank-sage",
                        "residual-sage",
                        "live-sage",
                    ):
                        learned = (
                            repair_model.infer(guide, start, topo)[0]
                            if method
                            in (
                                "repair-hybrid",
                                "rank-sage",
                                "residual-sage",
                                "live-sage",
                            )
                            else None
                        )
                        ranker = None
                        if method == "rank-sage":
                            ranker = move_rank.predictor(rank_model, start, topo)
                        elif method == "residual-sage":
                            ranker = residual.Predictor(correction, start, topo)
                        elif method == "live-sage":
                            ranker = confidence.LivePredictor(live_model, start, topo)
                        placed, ctrl = hybrid.search(
                            target,
                            seed,
                            hybrid.priorities(start, sta, learned),
                            budget,
                            ranker=ranker,
                        )
                    else:
                        placed, ctrl = efficient(
                            target, seed, None, budget=budget, warm_start=True
                        )
                    elapsed = perf_counter() - budget.start
                    if not budget.attempts:
                        raise ValueError("Increase placement budget")
                    completed.append(
                        (
                            method,
                            placed,
                            elapsed,
                            budget.attempts,
                            ctrl.guided,
                            ctrl.guided_accepted,
                            getattr(ctrl, "ranked", 0),
                            getattr(getattr(ctrl, "ranker", None), "overrides", 0),
                            ctrl.refreshes,
                            getattr(getattr(ctrl, "ranker", None), "suggested", 0),
                        )
                    )
                    if elapsed > seconds * 1.02:
                        config["retry_blocks"].append([name, seed, method, elapsed])
                        break
                else:
                    break
            else:
                raise ValueError(
                    f"Timing overrun on {name} seed {seed}. Increase the search budget or reduce machine load."
                )
            for (
                method,
                placed,
                elapsed,
                attempts,
                guided,
                accepted,
                ranked,
                overrides,
                refreshes,
                suggested,
            ) in completed:
                placed = replace(placed, nets=c.nets)
                folder = output / f"{name}-{seed}-{method}"
                folder.mkdir()
                placed.save(folder / "placement.json")
                emit(folder, module, placed, 1.0)
                row = {
                    "design": name,
                    "seed": seed,
                    "method": method,
                    "cells": len(c.macros),
                    "folder": folder.name,
                    "elapsed_s": elapsed,
                    "attempts": attempts,
                    "hpwl_um": Grid(placed).metrics().hpwl / 1000,
                }
                if repair_mode:
                    ds, dh = repair_model.infer(guide, placed, topo)[1]
                    row.update(
                        guided=guided,
                        guided_accepted=accepted,
                        setup_delta_prediction_ns=ds,
                        hold_delta_prediction_ns=dh,
                    )
                if moves is not None:
                    row["ranked"] = ranked
                if residual_mode:
                    row.update(overrides=overrides, refreshes=refreshes)
                if trajectories is not None:
                    row["suggested"] = suggested
                for k in models:
                    row[k + "_prediction_ns"] = predict(k, placed)[1]
                print(folder.name, round(elapsed, 4), attempts, flush=True)
                tasks.append(row)
    (output / "settings.json").write_text(json.dumps(config, indent=2))
    (output / "placements.json").write_text(json.dumps(tasks, indent=2))
    if closure_mode:
        closure.evaluate(output, tasks, binary, platform, jobs, margin=margin)
    else:
        evaluate(output, tasks, binary, platform, jobs)
    finish(output, config, tasks)


def finish(output, config, rows):
    import csv

    config["analysis"] = statistics(config, rows)
    if config.get("stage") == "post_global_repair":
        before = [dict(r, setup_ns=r["before_setup_ns"]) for r in rows]
        config["analysis"]["before_pairs"] = statistics(config, before)["pairs"]
    if "repair-hybrid" in config.get("labels", {}):
        from .hybrid import diagnostics

        config["analysis"]["repair"] = diagnostics(
            rows,
            config["setup_margin_ns"],
            config["hold_guard_ns"],
            config["training_median_ns"],
        )
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (output / "summary.json").write_text(
        json.dumps({"settings": config, "rows": rows}, indent=2)
    )


def paired_effect(groups):
    """Bootstrap paired differences in ps within each fixed design."""
    from random import Random
    from statistics import fmean

    changes = [x for group in groups for x in group]
    rng = Random(91)
    means = sorted(
        fmean(v for group in groups for v in rng.choices(group, k=len(group)))
        for _ in range(10000)
    )
    return {
        "mean_ps": fmean(changes),
        "wins": sum(x > 0 for x in changes),
        "n": len(changes),
        "interval_ps": [means[250], means[9749]],
    }


def statistics(config, rows):
    """Resample paired seed differences within each fixed design."""
    from statistics import fmean

    methods = config.get("labels", METHODS)
    keys = {(r["design"], r["seed"], r["method"]): r for r in rows}
    expected = {
        (d, s, m) for d in config["designs"] for s in config["seeds"] for m in methods
    }
    if (
        not expected
        or len(keys) != len(rows)
        or set(keys) != expected
        or any("error" in r for r in rows)
    ):
        raise ValueError("Incomplete or duplicated paired study")
    result = []
    references = (
        ("timing-sa", "symmetric", "electrical", "targeted-sa")
        if "repair-hybrid" in methods
        else ("indexed-sa", "timing-sa", "symmetric")
    )
    if "rank-sage" in methods:
        references = ("timing-sa", "repair-hybrid")
    if "residual-sage" in methods:
        references = ("timing-sa", "repair-hybrid", "rank-sage")
    if "live-sage" in methods:
        references = ("timing-sa", "repair-hybrid", "rank-sage", "residual-sage")
    for reference in references:
        for name in methods:
            if reference == name:
                continue
            groups = []
            for d in config["designs"]:
                groups.append(
                    [
                        (
                            keys[d, s, name]["setup_ns"]
                            - keys[d, s, reference]["setup_ns"]
                        )
                        * 1000
                        for s in config["seeds"]
                    ]
                )
            result.append(
                {"method": name, "reference": reference, **paired_effect(groups)}
            )
    return {
        "pairs": result,
        "prediction_mae_ps": {
            k: fmean(abs(r[k + "_prediction_ns"] - r["setup_ns"]) * 1000 for r in rows)
            for k in (
                "electrical" if "electrical" in methods else "directed",
                "symmetric",
            )
            if k in methods
        },
    }


def report(output):
    config = json.loads((output / "settings.json").read_text())
    indexed = json.loads((output / "placements.json").read_text())
    rows = [
        json.loads((output / r["folder"] / "metrics.json").read_text()) for r in indexed
    ]
    finish(output, config, rows)
