"""Repair-aware proposal selection on top of timing-weighted indexed SA."""

import json
import re
from pathlib import Path
from random import Random
from statistics import fmean, median

from .classical import _cost, refine
from .directed import evaluate, initial
from .efficient import Efficient
from .netlist import digest, parse_yosys
from .objective import DEFAULT
from .openroad import PLATFORM, emit

SETUP_MARGIN = 0.070
HOLD_MARGIN = 0.005


def augment(output, rows, config, expand, binary, platform, jobs):
    """Add seeded, connectivity-based starts from independent mapped designs."""
    additional = []
    for name, source in expand:
        if (
            not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", name)
            or name in config["designs"]
        ):
            raise ValueError("Expected new, distinct top module names")
        path = Path(source)
        circuit, _ = parse_yosys(path, platform / PLATFORM[1], name)
        module = json.loads(path.read_text())["modules"][name]
        config["designs"][name] = digest(path)
        for seed in range(101, 121):
            folder = output / f"{name}-{seed}-start"
            folder.mkdir()
            start = initial(circuit, seed)
            start.save(folder / "placement.json")
            emit(folder, module, start, 1.0)
            additional.append({"folder": folder.name, "design": name, "seed": seed})
    evaluate(output, additional, binary, platform, jobs)
    rows.extend(
        {"folder": r["folder"], "design": r["design"], "seed": r["seed"]}
        for r in additional
    )


KINDS = ("setup", "hold")


def deltas(row):
    return [row[k + "_ns"] - row["before_" + k + "_ns"] for k in KINDS]


def training_medians(rows):
    """Fit a constant prediction per check, minimizing absolute training error."""
    return {k: median(deltas(r)[i] for r in rows) for i, k in enumerate(KINDS)}


def diagnostics(rows, setup, hold, medians):
    result = {"guarded": {}}
    for i, k in enumerate(KINDS):
        actual = [deltas(r)[i] for r in rows]
        result[k + "_mae_ps"] = 1000 * fmean(
            abs(r[k + "_delta_prediction_ns"] - y)
            for r, y in zip(rows, actual, strict=True)
        )
        result[k + "_median_mae_ps"] = 1000 * fmean(abs(y - medians[k]) for y in actual)
        result[k + "_zero_mae_ps"] = 1000 * fmean(map(abs, actual))
    for r in rows:
        passed = r["setup_ns"] >= setup and r["hold_ns"] >= hold and r["overflow"] == 0
        result["guarded"][r["method"]] = result["guarded"].get(r["method"], 0) + int(
            passed
        )
    return result


def priorities(c, sta, learned=None):
    values = {m.name: 0.0 for m in c.macros}
    for net, score in zip(c.nets, sta, strict=True):
        for p in net.pins:
            values[p.macro] = max(values[p.macro], score)
    if learned is not None:
        for m, v in zip(c.macros, learned, strict=True):
            values[m.name] += v
    return values


class Guided(Efficient):
    """Spend a fraction of relocation slots on competitive legal proposals."""

    capture = None
    ranker = None
    ranked = 0

    def refresh(self, c, fraction):
        self.ranker.refresh(c)
        self.refreshes += 1
        self.next_refresh = 1

    def choose(self, m, c, layout, grid, incident, index, step, fraction):
        rng = self.guidance_rng
        if rng.random() > (0.5 if step - self.last_gain >= 2 * len(layout) else 0.25):
            return None
        src = max(
            [m] + [layout[rng.choice(c.macros).name] for _ in range(2)],
            key=lambda a: self.model[a.name],
        )
        moves, _ = index.sample(c, src, rng, 3)
        if not moves:
            return None
        # Limit work on high fanout nets only during proposal ranking.
        nets = [c.nets[i] for i in incident[src.name] if len(c.nets[i].pins) <= 64]

        if self.capture is not None and len(moves) == 3:
            self.capture(fraction, src, moves, layout)
        if self.ranker is not None and len(moves) > 1:
            self.ranked += 1
            self.guided += 1
            return self.ranker(src, moves, nets, layout)

        def cost(dest):
            layout[src.name] = dest
            return sum(_cost(n, layout) for n in nets)

        try:
            best = min(moves, key=cost)
        finally:
            layout[src.name] = src
        self.guided += 1
        return best


def search(c, seed, priority, budget, ranker=None):
    ctrl = Guided(
        Random(seed + 2), Random(seed + 3), True, {}, model=priority, next_refresh=1
    )
    ctrl.ranker = ranker
    if hasattr(ranker, "refresh"):
        ctrl.next_refresh = 0.5
    return refine(
        c, seed + 1, True, weights=DEFAULT, controller=ctrl, budget=budget
    ), ctrl
