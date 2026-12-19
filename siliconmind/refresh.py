"""GASA v0.6.1: periodically refreshed, confidence-weighted legal proposals."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from math import hypot, isfinite, sqrt
from pathlib import Path
from random import Random

from .gasa import Annealer
from .model import Circuit, Macro
from .objective import DEFAULT, Weights
from .placement import overlaps, place

Predictions = dict[str, tuple[float, float, float]]
Predictor = Callable[[Circuit], Predictions]


def consensus(moves: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Signal relative to disagreement and a 1% die-scale noise floor."""
    dx = sum(x for x, _ in moves) / len(moves)
    dy = sum(y for _, y in moves) / len(moves)
    spread = sqrt(sum((x - dx) ** 2 + (y - dy) ** 2 for x, y in moves) / len(moves))
    signal = hypot(dx, dy)
    return dx, dy, signal / (signal + spread + 0.01)


def load_ensemble(path: Path, *, single: bool = False) -> Predictor:
    try:
        import torch

        from .learning import MULTI_TASK, decode_model
        from .sage import graph
    except ModuleNotFoundError as exc:
        if exc.name != "torch":
            raise
        raise ValueError("Install the ml extra for GraphSAGE") from exc
    data = json.loads(path.read_text(encoding="utf8"))
    if (
        not isinstance(data, dict)
        or data.get("task") != MULTI_TASK
        or not isinstance(data.get("members"), list)
        or len(data["members"]) != 3
    ):
        raise ValueError("Expected a three-member multi-objective ensemble")
    models = [decode_model(item, MULTI_TASK) for item in data["members"]]
    if single:
        models = models[:1]
    torch.set_num_threads(1)

    @torch.inference_mode()
    def predict(c: Circuit) -> Predictions:
        inputs = graph(c)
        outputs = [model(inputs).tolist() for model in models]
        return {
            m.name: consensus(list(moves))
            for m, *moves in zip(c.macros, *outputs, strict=True)
        }

    return predict


@dataclass
class Refreshed(Annealer):
    predictor: Predictor | None = None
    confidence: dict[str, float] = field(default_factory=dict)
    refreshes: int = 0
    probes: int = 0
    skipped: int = 0
    fallbacks: int = 0
    next_refresh: float = 0
    probe_limit: int = 6
    static: bool = False
    gate: bool = True

    def refresh(self, c: Circuit, fraction: float) -> None:
        if self.predictor is None:
            raise ValueError("Missing ensemble")
        predictions = self.predictor(c)
        for m in c.macros:
            if m.name not in predictions:
                raise ValueError("Missing cell prediction")
            dx, dy, trust = predictions[m.name]
            if not all(map(isfinite, (dx, dy, trust))) or not 0 <= trust <= 1:
                raise ValueError("Invalid ensemble prediction")
            self.targets[m.name] = (
                m.origin[0] + dx * c.width,
                m.origin[1] + dy * c.height,
            )
            self.confidence[m.name] = trust
        self.refreshes += 1
        self.next_refresh = 1.0 if self.static else (int(fraction * 4) + 1) / 4

    def redirect(
        self, m: Macro, c: Circuit, fraction: float, layout: dict[str, Macro]
    ) -> Macro | None:
        rng = self.guidance_rng
        if rng.random() >= 1 - fraction:
            return None
        if rng.random() >= self.confidence[m.name] and self.gate:
            self.skipped += 1
            return None
        self.guided += 1
        tx, ty = self.targets[m.name]
        x, y = m.origin
        # Try the prediction first, then sample around partial steps toward it.
        for i in range(self.probe_limit):
            self.probes += 1
            alpha = 1.0 if i == 0 else rng.uniform(0.2, 1)
            jitter = 0 if i == 0 else 0.35 * i
            u = round(x + alpha * (tx - x) + rng.uniform(-jitter, jitter) * m.width)
            v = round(y + alpha * (ty - y) + rng.uniform(-jitter, jitter) * m.height)
            u = max(0, min(c.width - m.width, u))
            v = max(0, min(c.height - m.height, v))
            if (u, v) == (x, y):
                continue
            proposal = replace(m, x=u, y=v)
            if not any(
                k != m.name and overlaps(proposal, b) for k, b in layout.items()
            ):
                return proposal
        self.fallbacks += 1
        return None

    def record(
        self,
        step: int,
        total: int,
        n: int,
        current: float,
        best: float,
        *,
        progress: float | None = None,
    ) -> None:
        super().record(step, total, n, current, best, progress=progress)
        self.history[-1].update(
            refreshes=self.refreshes,
            probes=self.probes,
            skipped=self.skipped,
            fallbacks=self.fallbacks,
        )


def improved(
    c: Circuit,
    seed: int,
    predictor: Predictor,
    weights: Weights = DEFAULT,
    *,
    budget=None,
    steps_per_macro: int = 60,
    probe_limit: int = 6,
    static: bool = False,
    gate: bool = True,
) -> tuple[Circuit, Refreshed]:
    from .classical import refine

    if probe_limit < 1:
        raise ValueError("Expected positive probe limit")
    initial = place(c, seed)
    control = Refreshed(
        Random(seed + 2),
        Random(seed + 3),
        True,
        {},
        predictor=predictor,
        probe_limit=probe_limit,
        static=static,
        gate=gate,
    )
    result = refine(
        initial,
        seed + 1,
        True,
        steps_per_macro,
        weights=weights,
        controller=control,
        budget=budget,
    )
    return result, control
