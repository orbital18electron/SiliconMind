from math import ceil, sqrt
from random import Random

from .model import Circuit, Macro, Net, Pin

MODES = ("random", "clustered", "hierarchical")


def generate(count: int, mode: str, seed: int) -> Circuit:
    """Sample 2N nets. Clustered nets favor groups of four, hierarchical
    nets sample nested groups of four, sixteen and the full design.
    """
    if count < 2 or mode not in MODES:
        raise ValueError("Expected at least two macros and a supported mode")
    rng = Random(seed)
    macros = tuple(
        Macro(f"M{i}", rng.randint(6, 12), rng.randint(6, 12)) for i in range(count)
    )
    side = ceil(19 * sqrt(count))
    nets = []
    for _ in range(2 * count):
        size = count
        if mode == "clustered":
            size = rng.choice([4, 4, 4, 4, count])
        elif mode == "hierarchical":
            size = rng.choice([4, 4, 16, count])
        start = rng.randrange(count) // size * size
        pool = macros[start : start + size]
        if len(pool) < 2:
            pool = macros
        members = rng.sample(pool, rng.randint(2, min(5, len(pool))))
        nets.append(
            Net(tuple(Pin(m.name, m.width // 2, m.height // 2) for m in members))
        )
    return Circuit(side, side, macros, tuple(nets))
