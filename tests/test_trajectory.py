from dataclasses import replace

from siliconmind.generate import generate
from siliconmind.hybrid import search
from siliconmind.placement import place, validate
from siliconmind.trajectory import STAGES, collect


def test_observing_live_moves_preserves_trajectory():
    start = place(generate(24, "hierarchical", 6400), 17)
    priority = {m.name: 0.0 for m in start.macros}
    result, frames = collect(start, priority, 961)
    assert result == search(start, 961, priority, None)[0]
    assert len(frames) == 3
    for phase, (fraction, frame, src, moves) in zip(STAGES, frames, strict=True):
        assert phase <= fraction < 1
        assert frame.nets == start.nets
        assert len({m.origin for m in moves}) == 3 and src not in moves
        for m in moves:
            validate(
                replace(frame, macros=tuple(m if p == src else p for p in frame.macros))
            )
