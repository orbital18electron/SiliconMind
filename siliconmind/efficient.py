"""Indexed annealing with short-lived batches of relocation recommendations."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from math import isfinite, isqrt
from random import Random

from .gasa import Annealer
from .model import Circuit
from .moves import features
from .objective import DEFAULT
from .placement import overlaps, place


class SpatialIndex:
    """Index every bin touched by the half-open rectangle, including large cells."""

    def __init__(self, c: Circuit):
        self.side = isqrt(len(c.macros))
        self.dx = (c.width + self.side - 1) // self.side
        self.dy = (c.height + self.side - 1) // self.side
        self.bins = [{} for _ in range(self.side**2)]
        self.commit({}, {m.name: m for m in c.macros})

    def touched(self, x, y, w, h):
        left = x // self.dx
        right = (x + w - 1) // self.dx
        for j in range(y // self.dy, (y + h - 1) // self.dy + 1):
            for i in range(left, right + 1):
                yield self.bins[j * self.side + i]

    def commit(self, old, new):
        for m in old.values():
            for bucket in self.touched(*m.origin, m.width, m.height):
                del bucket[m.name]
        for m in new.values():
            for bucket in self.touched(*m.origin, m.width, m.height):
                bucket[m.name] = m

    def blocked(self, m, ignored):
        for bucket in self.touched(*m.origin, m.width, m.height):
            for name, b in bucket.items():
                if name not in ignored and overlaps(m, b):
                    return True
        return False

    def sample(self, c, m, rng, width):
        """Avoid constructing rejected macros in the inner sampling loop."""
        seen = {m.origin}
        moves = []
        w, h = m.width, m.height
        for _probe in range(1, 4 * width + 1):
            x = rng.randrange(c.width - w + 1)
            y = rng.randrange(c.height - h + 1)
            if (x, y) in seen:
                continue
            seen.add((x, y))
            if any(
                b.name != m.name
                and x < b.x + b.width
                and b.x < x + w
                and y < b.y + b.height
                and b.y < y + h
                for bucket in self.touched(x, y, w, h)
                for b in bucket.values()
            ):
                continue
            moves.append(replace(m, x=x, y=y))
            if len(moves) == width:
                break
        return moves, _probe


@dataclass
class Efficient(Annealer):
    model: object = None
    fixed_width: int | None = None
    batch_size: int = 4
    selective: bool = True
    predict: Callable | None = None
    pending: deque = field(default_factory=deque)
    next_refresh: float = 0
    last_gain: int = 0
    probes: int = 0
    alternatives: int = 0
    refreshes: int = 0
    skipped: int = 0
    fallbacks: int = 0
    batches: int = 0
    stale: int = 0
    widths: dict = field(default_factory=lambda: {2: 0, 3: 0, 4: 0})

    def refresh(self, c, fraction):
        from .quality import batch_predictor

        self.predict = batch_predictor(self.model, c)
        self.pending.clear()
        self.next_refresh = (int(fraction * 4) + 1) / 4
        self.refreshes += 1

    def policy(self, step, n, fraction):
        # Spend extra work on stalls. Taper random long-range moves as SA cools.
        if step - self.last_gain >= 2 * n:
            return 0.6, 4
        if fraction < 0.35:
            return 0.65, 3
        return (0.35 if fraction < 0.7 else 0.12), 2

    def prepare(self, m, c, layout, grid, incident, index, step, width):
        rng = self.guidance_rng
        groups = []
        inputs = []
        # The first group serves this step. Other uniform cell draws serve future
        # relocation slots, never multiple moves in one annealing step.
        for i in range(min(self.batch_size, len(layout))):
            src = m if i == 0 else layout[rng.choice(c.macros).name]
            moves, used = index.sample(c, src, rng, width)
            self.probes += used
            self.alternatives += len(moves)
            self.widths[width] += 1
            groups.append((src, moves))
            if len(moves) > 1:
                inputs.append(
                    (src.name, features(grid, layout, incident[src.name], moves))
                )
        if inputs:
            self.batches += 1
        values = iter(self.predict(inputs) if inputs else [])
        for src, moves in groups:
            if len(moves) > 1:
                scores = next(values)
                if not all(map(isfinite, scores)):
                    raise ValueError("Invalid predicted deltas")
                moves = [
                    b
                    for _, b in sorted(
                        zip(scores, moves, strict=True), key=lambda pair: pair[0]
                    )
                ]
            self.pending.append((step, src, moves))

    def choose(self, m, c, layout, grid, incident, index, step, fraction):
        probability, width = self.policy(step, len(layout), fraction)
        width = self.fixed_width or width
        if self.guidance_rng.random() >= probability and self.selective:
            self.skipped += 1
            return None
        while self.pending:
            created, src, moves = self.pending[0]
            if step - created <= 32 and layout[src.name] == src:
                break
            self.stale += 1
            self.pending.popleft()
        if not self.pending:
            self.prepare(m, c, layout, grid, incident, index, step, width)
        _, src, moves = self.pending.popleft()
        for dest in moves:
            if not index.blocked(dest, (src.name,)):
                self.guided += 1
                return dest
        self.fallbacks += 1
        return None

    def record(self, *args, **kwargs):
        super().record(*args, **kwargs)
        self.history[-1].update(
            probes=self.probes,
            alternatives=self.alternatives,
            refreshes=self.refreshes,
            skipped=self.skipped,
            fallbacks=self.fallbacks,
            stale=self.stale,
            batches=self.batches,
            widths=self.widths.copy(),
        )


def efficient(
    c,
    seed,
    model,
    *,
    steps_per_macro=60,
    budget=None,
    fixed_width=None,
    batch_size=4,
    selective=True,
    warm_start=False,
):
    """Use model=None for the matched indexed adaptive-SA control."""
    from .classical import refine

    if fixed_width not in (None, 2, 3, 4) or batch_size not in (1, 4):
        raise ValueError("Expected 2–4 destinations and batch size 1 or 4")
    ctrl = Efficient(
        Random(seed + 2),
        Random(seed + 3),
        True,
        {},
        model=model,
        fixed_width=fixed_width,
        batch_size=batch_size,
        selective=selective,
        next_refresh=0 if model is not None else 1,
    )
    result = refine(
        c if warm_start else place(c, seed),
        seed + 1,
        True,
        steps_per_macro,
        weights=DEFAULT,
        controller=ctrl,
        budget=budget,
    )
    return result, ctrl
