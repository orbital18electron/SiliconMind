from collections.abc import Iterator
from dataclasses import replace
from random import Random

from .model import Circuit, Macro


def overlaps(a: Macro, b: Macro) -> bool:
    """Positive intersection area. Shared edges are legal."""
    x, y = a.origin
    u, v = b.origin
    return x < u + b.width and u < x + a.width and y < v + b.height and v < y + a.height


def validate(c: Circuit) -> None:
    for m in c.macros:
        x, y = m.origin
        if x < 0 or y < 0 or x + m.width > c.width or y + m.height > c.height:
            raise ValueError(f"{m.name} outside die")
    active = []
    for b in sorted(c.macros, key=lambda m: m.origin[0]):
        active = [a for a in active if a.origin[0] + a.width > b.origin[0]]
        for a in active:
            if overlaps(a, b):
                raise ValueError(f"{a.name} overlaps {b.name}")
        active.append(b)


def net_points(c: Circuit) -> Iterator[tuple[float, list[tuple[int, int]]]]:
    origins = {m.name: m.origin for m in c.macros}
    for net in c.nets:
        yield (
            net.weight,
            [
                (origins[p.macro][0] + p.dx, origins[p.macro][1] + p.dy)
                for p in net.pins
            ],
        )


def hpwl(c: Circuit) -> float:
    """Sum weighted bounding box half-perimeters over hyperedges."""
    total = 0.0
    for weight, points in net_points(c):
        xs, ys = zip(*points, strict=True)
        total += weight * (max(xs) - min(xs) + max(ys) - min(ys))
    return total


def place(c: Circuit, seed: int, attempts: int = 500) -> Circuit:
    """Place large macros first, sampling legal origins by rejection."""
    if (
        any(m.width > c.width or m.height > c.height for m in c.macros)
        or sum(m.width * m.height for m in c.macros) > c.width * c.height
    ):
        raise ValueError("Infeasible die dimensions or area")
    rng = Random(seed)
    placed: dict[str, Macro] = {}
    for m in sorted(c.macros, key=lambda m: -m.width * m.height):
        for _ in range(attempts):
            candidate = replace(
                m,
                x=rng.randint(0, c.width - m.width),
                y=rng.randint(0, c.height - m.height),
            )
            if not any(overlaps(candidate, b) for b in placed.values()):
                placed[m.name] = candidate
                break
        else:
            raise ValueError(
                f"Search exhausted for {m.name}. Try another seed or larger die"
            )
    return replace(c, macros=tuple(placed[m.name] for m in c.macros))
