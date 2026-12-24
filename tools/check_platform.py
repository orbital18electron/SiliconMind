"""Validate the public static examples using the installed CPU-only package."""

import json
from dataclasses import replace
from pathlib import Path

from siliconmind.generate import generate
from siliconmind.objective import Grid
from siliconmind.placement import place, validate


def verify():
    examples = json.loads(Path("platform/examples.json").read_text())
    for mode, count in (("hierarchical", 24), ("clustered", 48), ("random", 64)):
        source = generate(count, mode, 7)
        data = examples[mode]
        assert (data["width"], data["height"]) == (source.width, source.height)
        assert data["cells"] == [[m.width, m.height] for m in source.macros]
        assert data["nets"] == [[int(p.macro[1:]) for p in n.pins] for n in source.nets]
        for method in ("random", "greedy", "anneal", "multi", "gasa-064"):
            row = data["results"][method]
            placed = replace(
                source,
                macros=tuple(
                    replace(m, x=x, y=y)
                    for m, (x, y) in zip(source.macros, row["xy"], strict=True)
                ),
            )
            validate(placed)
            if method == "random":
                assert placed == place(source, 42)
            grid = Grid(placed)
            assert list(grid.metrics()) == row["metrics"]
            assert grid.demand == row["demand"]
            assert grid.fill == row["fill"]


if __name__ == "__main__":
    verify()
