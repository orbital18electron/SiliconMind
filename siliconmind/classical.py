"""Fixed-orientation integer placement heuristics."""

from contextvars import ContextVar
from dataclasses import dataclass, replace
from itertools import count
from math import exp, isfinite
from random import Random
from time import perf_counter

from .efficient import Efficient, SpatialIndex
from .gasa import Annealer
from .model import Circuit, Macro, Net
from .moves import Ranked
from .objective import DEFAULT, Grid, Weights, score
from .placement import overlaps, place
from .refresh import Refreshed

ALGORITHMS = ("random", "bottom-left", "greedy", "anneal", "multi")
STEPS_PER_MACRO = 60
# A workbench worker can observe snapshots without changing solver RNG streams.
observer = ContextVar("placement_observer", default=None)


@dataclass
class Budget:
    """Shared time origin includes construction of the random placement and inference."""

    start: float
    seconds: float
    attempts: int = 0

    def __post_init__(self) -> None:
        if not isfinite(self.start) or not isfinite(self.seconds) or self.seconds <= 0:
            raise ValueError("Time budget must be finite and positive")

    def progress(self) -> float:
        return (perf_counter() - self.start) / self.seconds


def bottom_left(c: Circuit) -> Circuit:
    """Pack by decreasing area, minimizing (y,x) over legal origins."""
    placed: dict[str, Macro] = {}
    edges = {0}
    for m in sorted(c.macros, key=lambda m: -m.width * m.height):
        best = None
        # A left-stable origin touches the die or a previously placed right edge.
        for x in sorted(edges):
            if x + m.width > c.width:
                break
            spans = sorted(
                (b.origin[1], b.height)
                for b in placed.values()
                if x < b.origin[0] + b.width and b.origin[0] < x + m.width
            )
            y = 0
            for start, height in spans:
                if y + m.height <= start:
                    break
                y = max(y, start + height)
            if y + m.height <= c.height and (best is None or (y, x) < best):
                best = y, x
                if y == 0:
                    break
        if best is None:
            raise ValueError(f"Bottom-left could not fit {m.name}")
        y, x = best
        placed[m.name] = replace(m, x=x, y=y)
        edges.add(x + m.width)
    return replace(c, macros=tuple(placed[m.name] for m in c.macros))


def _cost(net: Net, layout: dict[str, Macro]) -> float:
    xs, ys = zip(
        *(
            (layout[p.macro].origin[0] + p.dx, layout[p.macro].origin[1] + p.dy)
            for p in net.pins
        ),
        strict=True,
    )
    return net.weight * (max(xs) - min(xs) + max(ys) - min(ys))


def refine(
    initial: Circuit,
    seed: int,
    anneal: bool,
    steps_per_macro: int = STEPS_PER_MACRO,
    *,
    weights: Weights | None = None,
    controller: Annealer | None = None,
    budget: Budget | None = None,
) -> Circuit:
    """Refine a legal initial state. Count rejected proposals against the budget."""
    if steps_per_macro < 1:
        raise ValueError("Expected positive steps per macro")
    if controller is not None and (not anneal or weights is None):
        raise ValueError("Controller requires weighted annealing")
    rng = Random(seed)
    layout = {m.name: m for m in initial.macros}
    names = list(layout)
    incident: dict[str, list[int]] = {name: [] for name in names}
    for i, net in enumerate(initial.nets):
        for name in {p.macro for p in net.pins}:
            incident[name].append(i)
    costs = [_cost(net, layout) for net in initial.nets]
    current = best = sum(costs)
    if weights is not None:
        grid = Grid(initial)
        reference = grid.metrics()
        current = best = score(reference, reference, weights)
    fast = controller if isinstance(controller, Efficient) else None
    index = SpatialIndex(initial) if fast else None
    snapshot = layout.copy()
    steps = len(names) * steps_per_macro
    temperature = max(current / len(names) * 0.15, 1e-12)
    report = observer.get()
    next_sample = 0.025
    completed = 0
    for step in count():
        fraction = budget.progress() if budget else step / steps
        if fraction >= 1:
            break
        if (
            isinstance(controller, (Refreshed, Ranked, Efficient))
            and fraction >= controller.next_refresh
        ):
            controller.refresh(
                replace(initial, macros=tuple(layout.values())), fraction
            )
            if budget and budget.progress() >= 1:
                break
        if report and fraction >= next_sample:
            report(step, fraction, best, snapshot)
            next_sample = fraction + 0.025
        if controller and step % (3 * len(names)) == 0:
            controller.record(step, steps, len(names), current, best, progress=fraction)
        completed = step + 1
        guided = False
        name = rng.choice(names)
        a = layout[name]
        x, y = a.origin
        # Exchange origins, sample the die, or nudge within one macro footprint.
        kind = rng.random()
        if kind < 0.3 and len(names) > 1:
            other = rng.choice(names)
            if other == name:
                continue
            b = layout[other]
            changes = {name: replace(a, x=b.x, y=b.y), other: replace(b, x=x, y=y)}
        elif kind < 0.5:
            changes = {
                name: replace(
                    a,
                    x=rng.randint(0, initial.width - a.width),
                    y=rng.randint(0, initial.height - a.height),
                )
            }
            if controller:
                if fast:
                    proposal = (
                        fast.choose(
                            a, initial, layout, grid, incident, index, step, fraction
                        )
                        if fast.model is not None
                        else None
                    )
                elif isinstance(controller, Ranked):
                    proposal = controller.choose(
                        a, initial, layout, grid, incident[name], reference
                    )
                else:
                    proposal = controller.redirect(a, initial, fraction, layout)
                if proposal is not None:
                    guided = True
                    changes = {proposal.name: proposal}
        else:
            changes = {
                name: replace(
                    a,
                    x=x + rng.randint(-a.width, a.width),
                    y=y + rng.randint(-a.height, a.height),
                )
            }
        if any(
            not (
                0 <= m.origin[0] <= initial.width - m.width
                and 0 <= m.origin[1] <= initial.height - m.height
            )
            or (
                index.blocked(m, changes)
                if index
                else any(k not in changes and overlaps(m, n) for k, n in layout.items())
            )
            for m in changes.values()
        ):
            continue
        if len(changes) == 2 and overlaps(*changes.values()):
            continue
        affected = sorted({i for key in changes for i in incident[key]})
        old = {key: layout[key] for key in changes}
        layout.update(changes)
        if weights is not None:
            cached = (
                controller.exact_grid
                if guided and isinstance(controller, Ranked)
                else None
            )
            if fast:
                # Grid.update replaces footprints. Save their references and the
                # small numerical arrays so rejection never re-evaluates nets.
                undo = (
                    grid.length,
                    grid.fill.copy(),
                    grid.demand.copy(),
                    grid.macros.copy(),
                    grid.nets.copy(),
                )
            if cached is None:
                grid.update(layout, changes, affected)
            candidate = score((cached or grid).metrics(), reference, weights)
            accepted = (
                controller.accept(candidate - current, fraction, len(names), guided)
                if controller
                else candidate <= current + 1e-12
            )
            if not accepted:
                layout.update(old)
                if fast:
                    grid.length, grid.fill, grid.demand, grid.macros, grid.nets = undo
                elif cached is None:
                    grid.update(layout, old, affected)
            else:
                if fast:
                    index.commit(old, changes)
                    if candidate < best:
                        fast.last_gain = step
                if cached is not None:
                    grid = cached
                current = candidate
                if current < best:
                    best = current
                    snapshot = layout.copy()
            continue
        updated = {i: _cost(initial.nets[i], layout) for i in affected}
        delta = sum(value - costs[i] for i, value in updated.items())
        if delta > 0 and (
            not anneal or rng.random() >= exp(-delta / (temperature * 0.001**fraction))
        ):
            layout.update(old)
            continue
        for i, value in updated.items():
            costs[i] = value
        current += delta
        if current < best:
            best = current
            snapshot = layout.copy()
    if budget:
        budget.attempts = completed
    if controller:
        controller.record(completed, steps, len(names), current, best, progress=1.0)
    if report:
        report(completed, 1, best, snapshot)
    return replace(initial, macros=tuple(snapshot.values()))


def solve(
    c: Circuit,
    seed: int,
    algorithm: str = "random",
    weights: Weights = DEFAULT,
    *,
    budget: Budget | None = None,
) -> Circuit:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"Unknown algorithm {algorithm}")
    if algorithm == "bottom-left":
        return bottom_left(c)
    initial = place(c, seed)
    if algorithm == "random":
        return initial
    if algorithm == "multi":
        return refine(initial, seed + 1, False, weights=weights, budget=budget)
    return refine(initial, seed + 1, anneal=algorithm == "anneal", budget=budget)
