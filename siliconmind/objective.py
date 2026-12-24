"""Bin-based routing and placement estimates for legal layouts."""

from math import isfinite, sqrt
from typing import NamedTuple

from .model import Circuit, Macro, Net

BINS = 6
Weights = tuple[float, float, float]
DEFAULT: Weights = (0.5, 0.3, 0.2)
Footprint = list[tuple[int, float]]


class Metrics(NamedTuple):
    hpwl: float
    congestion: float
    density: float


def check_weights(weights: Weights) -> None:
    if (
        len(weights) != 3
        or any(w < 0 for w in weights)
        or not isfinite(sum(weights))
        or sum(weights) <= 0
    ):
        raise ValueError("Expected three finite nonnegative weights with positive sum")


def score(values: Metrics, reference: Metrics, weights: Weights = DEFAULT) -> float:
    """Normalize to a fixed initial layout. Use unit scale for zero references."""
    check_weights(weights)
    return sum(
        w * v / (r or 1.0) for w, v, r in zip(weights, values, reference, strict=True)
    ) / sum(weights)


def _axis(lo: int, hi: int, extent: int) -> Footprint:
    """Fractions of a span in each bin. A line belongs to one bin."""
    if hi == lo:
        return [(min(BINS - 1, lo * BINS // extent), 1.0)]
    left, right = lo * BINS, hi * BINS
    return [
        (i, (min(right, (i + 1) * extent) - max(left, i * extent)) / (right - left))
        for i in range(left // extent, (right - 1) // extent + 1)
    ]


def _add(grid: list[float], parts: Footprint, sign: int) -> None:
    for i, value in parts:
        grid[i] += sign * value


class Grid:
    """Cache net and macro contributions so a move updates only incident bins."""

    def __init__(self, c: Circuit):
        self.c = c
        self.area = c.width * c.height / BINS**2
        self.utilization = sum(m.width * m.height for m in c.macros) / (
            c.width * c.height
        )
        self.demand = [0.0] * BINS**2
        self.fill = [0.0] * BINS**2
        self.length = 0.0
        layout = {m.name: m for m in c.macros}
        self.macros = {m.name: self.macro(m) for m in c.macros}
        self.nets = [self.net(n, layout) for n in c.nets]
        for parts in self.macros.values():
            _add(self.fill, parts, 1)
        for cost, parts in self.nets:
            self.length += cost
            _add(self.demand, parts, 1)

    def spread(self, x: int, y: int, u: int, v: int, amount: float) -> Footprint:
        xs = _axis(x, u, self.c.width)
        ys = _axis(y, v, self.c.height)
        return [
            (j * BINS + i, amount * dx * dy / self.area) for i, dx in xs for j, dy in ys
        ]

    def macro(self, m: Macro) -> Footprint:
        x, y = m.origin
        return self.spread(x, y, x + m.width, y + m.height, m.width * m.height)

    def net(self, n: Net, layout: dict[str, Macro]) -> tuple[float, Footprint]:
        xs, ys = zip(
            *(
                (layout[p.macro].origin[0] + p.dx, layout[p.macro].origin[1] + p.dy)
                for p in n.pins
            ),
            strict=True,
        )
        x, y, u, v = min(xs), min(ys), max(xs), max(ys)
        length = n.weight * (u - x + v - y)
        return length, self.spread(x, y, u, v, length)

    def metrics(self) -> Metrics:
        return Metrics(
            self.length,
            sum(sorted(self.demand)[-4:]) / 4,
            sqrt(sum((f - self.utilization) ** 2 for f in self.fill) / len(self.fill)),
        )

    def update(
        self, layout: dict[str, Macro], changed: dict[str, Macro], affected: list[int]
    ) -> None:
        for name, m in changed.items():
            _add(self.fill, self.macros[name], -1)
            self.macros[name] = self.macro(m)
            _add(self.fill, self.macros[name], 1)
        for i in affected:
            old, parts = self.nets[i]
            _add(self.demand, parts, -1)
            new, parts = self.net(self.c.nets[i], layout)
            self.nets[i] = (new, parts)
            _add(self.demand, parts, 1)
            self.length += new - old
