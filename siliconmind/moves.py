"""Shared candidate generation and incremental scoring for relocation ranking."""

from collections.abc import Callable
from copy import copy
from dataclasses import dataclass, replace
from math import isfinite
from random import Random

from .gasa import Annealer
from .model import Circuit, Macro
from .objective import BINS, DEFAULT, Grid, Metrics, score
from .placement import overlaps

WIDTH = 4
Layout = dict[str, Macro]


def candidates(c: Circuit, layout: Layout, m: Macro, rng: Random):
    """Bound the cost on crowded dies. Exclude duplicates and no-ops."""
    moves = []
    seen = {m.origin}
    for _probe in range(16):
        pos = (
            rng.randrange(c.width - m.width + 1),
            rng.randrange(c.height - m.height + 1),
        )
        if pos in seen:
            continue
        seen.add(pos)
        dest = replace(m, x=pos[0], y=pos[1])
        if any(k != m.name and overlaps(dest, b) for k, b in layout.items()):
            continue
        moves.append(dest)
        if len(moves) == WIDTH:
            break
    return moves, _probe + 1


def preview(
    grid: Grid, layout: Layout, affected: list[int], dest: Macro, reference: Metrics
):
    """Score one relocation without roundoff drift in the live annealing state."""
    return score(trial_grid(grid, layout, affected, dest).metrics(), reference)


def trial_grid(grid, layout, affected, dest):
    trial = copy(grid)
    # update replaces individual footprints, never mutating the shared entries.
    trial.fill = grid.fill.copy()
    trial.demand = grid.demand.copy()
    trial.nets = grid.nets.copy()
    trial.macros = grid.macros.copy()
    change = {dest.name: dest}
    trial.update(layout | change, change, affected)
    return trial


def features(grid: Grid, layout: Layout, affected: list[int], moves: list[Macro]):
    """Use current bins and connected pins, without scoring any hypothetical grid."""
    c = grid.c
    m = layout[moves[0].name]
    pins = [
        (
            (layout[p.macro].origin[0] + p.dx) / c.width,
            (layout[p.macro].origin[1] + p.dy) / c.height,
        )
        for i in affected
        for p in c.nets[i].pins
        if p.macro != m.name
    ]

    def point(b):
        x = (b.origin[0] + b.width / 2) / c.width
        y = (b.origin[1] + b.height / 2) / c.height
        k = int(y * BINS) * BINS + int(x * BINS)
        d = sum(abs(x - u) + abs(y - v) for u, v in pins) / max(1, len(pins))
        return x, y, k, d

    x, y, k, d = point(m)
    peak = max(grid.demand) or 1
    rows = []
    for dest in moves:
        u, v, j, e = point(dest)
        rows.append(
            [
                x,
                y,
                u,
                v,
                abs(u - x),
                abs(v - y),
                d,
                e,
                e - d,
                grid.fill[k],
                grid.fill[j],
                grid.demand[k] / peak,
                grid.demand[j] / peak,
                float(j == k),
            ]
        )
    return rows


@dataclass
class Choice:
    """One group of alternatives for a single cell in one snapshot."""

    cell: int
    inputs: list[list[float]]
    deltas: list[float]


@dataclass
class Ranked(Annealer):
    """Rank legal relocations. Leave exchanges, nudges and acceptance unchanged."""

    method: str = "first"
    model: object = None
    predict: Callable | None = None
    next_refresh: float = 0
    probes: int = 0
    refreshes: int = 0
    alternatives: int = 0
    fallbacks: int = 0
    exact_grid: Grid | None = None

    def refresh(self, c, fraction):
        from .quality import predictor

        self.predict = predictor(self.model, c)
        self.next_refresh = (int(fraction * 4) + 1) / 4
        self.refreshes += 1

    def choose(self, m, c, layout, grid, affected, reference):
        moves, used = candidates(c, layout, m, self.guidance_rng)
        self.probes += used
        self.alternatives += len(moves)
        self.exact_grid = None
        if not moves:
            self.fallbacks += 1
            return None
        self.guided += 1
        if len(moves) == 1 or self.method == "first":
            return moves[0]
        if self.method == "exact":
            trials = [trial_grid(grid, layout, affected, b) for b in moves]
            idx = min(
                range(len(moves)), key=lambda i: score(trials[i].metrics(), reference)
            )
            self.exact_grid = trials[idx]
        else:
            values = self.predict(m.name, features(grid, layout, affected, moves))
            if not all(map(isfinite, values)):
                raise ValueError("Invalid predicted deltas")
            idx = min(range(len(moves)), key=values.__getitem__)
        return moves[idx]

    def record(self, *args, **kwargs):
        super().record(*args, **kwargs)
        self.history[-1].update(
            probes=self.probes,
            refreshes=self.refreshes,
            alternatives=self.alternatives,
            fallbacks=self.fallbacks,
        )


def ranked(c, seed, model=None, method="gasa-063", *, budget=None, steps_per_macro=60):
    from .classical import refine
    from .placement import place

    if method not in ("gasa-063", "local", "first", "exact") or (
        method in ("local", "gasa-063")
    ) != (model is not None):
        raise ValueError("Incompatible ranking method and model")
    control = Ranked(
        Random(seed + 2),
        Random(seed + 3),
        True,
        {},
        method=method,
        model=model,
        next_refresh=0 if model is not None else 1,
    )
    result = refine(
        place(c, seed),
        seed + 1,
        True,
        steps_per_macro,
        weights=DEFAULT,
        controller=control,
        budget=budget,
    )
    return result, control
