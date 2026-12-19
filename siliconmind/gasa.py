"""Graph-guided proposals and feedback-controlled simulated annealing."""

from collections.abc import Callable
from dataclasses import dataclass, field
from math import exp, isfinite
from pathlib import Path
from random import Random

from .model import Circuit, Macro
from .objective import DEFAULT, Weights
from .placement import place

Guide = Callable[[Circuit], dict[str, tuple[float, float]]]
VARIANTS = ("weighted-sa", "adaptive-sa", "guided-sa", "gasa")


def load_guide(path: Path) -> Guide:
    try:
        import torch

        from .learning import load_model
        from .sage import graph
    except ModuleNotFoundError as exc:
        if exc.name != "torch":
            raise
        raise ValueError("Install SiliconMind with the ml extra for GraphSAGE") from exc
    torch.set_num_threads(1)
    model = load_model(path)

    @torch.inference_mode()
    def targets(initial: Circuit) -> dict[str, tuple[float, float]]:
        moves = model(graph(initial)).tolist()
        return {
            m.name: (
                m.origin[0] + dx * initial.width,
                m.origin[1] + dy * initial.height,
            )
            for m, (dx, dy) in zip(initial.macros, moves, strict=True)
        }

    return targets


@dataclass
class Annealer:
    """One controller per solve. Only legal uphill proposals inform feedback."""

    rng: Random
    guidance_rng: Random
    adaptive: bool
    targets: dict[str, tuple[float, float]]
    scale: float = 1.0
    uphill: int = 0
    accepted: int = 0
    guided: int = 0
    guided_legal: int = 0
    guided_accepted: int = 0
    history: list[dict] = field(default_factory=list)

    def temperature(self, fraction: float, n: int) -> float:
        return 0.15 / n * 0.001**fraction * self.scale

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
        fraction = step / total if progress is None else progress
        rate = self.accepted / self.uphill if self.uphill else None
        if self.adaptive and rate is not None and fraction < 1:
            # Speed up cooling when too many worsening moves pass, ease it otherwise.
            target = 0.25 * (1 - fraction)
            self.scale = min(4.0, max(0.25, self.scale * exp(1.5 * (target - rate))))
        self.history.append(
            {
                "step": step,
                "current": current,
                "best": best,
                "temperature": self.temperature(fraction, n),
                "uphill": self.uphill,
                "uphill_accepted": self.accepted,
                "guided": self.guided,
                "guided_legal": self.guided_legal,
                "guided_accepted": self.guided_accepted,
            }
        )
        self.uphill = self.accepted = 0

    def redirect(
        self, m: Macro, c: Circuit, fraction: float, layout: dict[str, Macro]
    ) -> Macro | None:
        from dataclasses import replace

        if not self.targets or self.guidance_rng.random() >= 1 - fraction:
            return None
        self.guided += 1
        tx, ty = self.targets[m.name]
        alpha = self.guidance_rng.uniform(0.3, 1.0)
        x, y = m.origin
        u = round(x + alpha * (tx - x) + self.guidance_rng.uniform(-0.5, 0.5) * m.width)
        v = round(
            y + alpha * (ty - y) + self.guidance_rng.uniform(-0.5, 0.5) * m.height
        )
        return replace(
            m,
            x=max(0, min(c.width - m.width, u)),
            y=max(0, min(c.height - m.height, v)),
        )

    def accept(self, delta: float, fraction: float, n: int, guided: bool) -> bool:
        self.guided_legal += guided
        ok = True
        if delta > 1e-12:
            self.uphill += 1
            ok = self.rng.random() < exp(-delta / self.temperature(fraction, n))
            self.accepted += ok
        self.guided_accepted += guided and ok
        return ok


def optimize(
    c: Circuit,
    seed: int,
    guide: Guide | None,
    weights: Weights = DEFAULT,
    variant: str = "gasa",
    steps_per_macro: int = 60,
    *,
    budget=None,
) -> tuple[Circuit, Annealer]:
    from .classical import refine

    if variant not in VARIANTS:
        raise ValueError(f"Unknown annealing variant {variant}")
    initial = place(c, seed)
    targets = {}
    if variant in ("gasa", "guided-sa"):
        if guide is None:
            raise ValueError("Graph guidance requires a checkpoint")
        targets = guide(initial)
        if set(targets) != {m.name for m in initial.macros} or any(
            not isfinite(v) for point in targets.values() for v in point
        ):
            raise ValueError("Missing or invalid cell targets")
    controller = Annealer(
        Random(seed + 2), Random(seed + 3), variant in ("gasa", "adaptive-sa"), targets
    )
    result = refine(
        initial,
        seed + 1,
        True,
        steps_per_macro,
        weights=weights,
        controller=controller,
        budget=budget,
    )
    return result, controller
