from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from .model import Circuit
from .placement import hpwl, net_points, validate


def render(c: Circuit, path: Path) -> None:
    validate(c)
    fig = Figure(figsize=(8, 8), layout="constrained")
    ax = fig.subplots()
    draw(ax, c)
    ax.set_title(
        f"SiliconMind    /    {len(c.macros)} macros    ·    {len(c.nets)} nets    ·    HPWL {hpwl(c):,.2f}",
        loc="left",
        pad=16,
    )
    ax.set_xlabel("Die coordinates   /   Lines show connectivity only", labelpad=12)
    fig.savefig(path, dpi=160)


def draw(ax: Axes, c: Circuit, labels: bool = True) -> None:
    ax.set(xlim=(0, c.width), ylim=(0, c.height), aspect="equal", facecolor="#f0f5fa")
    for _, points in net_points(c):
        xs, ys = zip(*points, strict=True)
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        for x, y in points:
            ax.plot([x, cx], [y, cy], color="#3573ac", alpha=0.28, lw=0.85, zorder=1)
    for m in c.macros:
        x, y = m.origin
        ax.add_patch(
            Rectangle((x, y), m.width, m.height, fc="#105663", ec="#082c44", zorder=2)
        )
        if labels and len(c.macros) <= 48:
            ax.text(
                x + m.width / 2,
                y + m.height / 2,
                m.name,
                ha="center",
                va="center",
                color="white",
                fontsize=8,
            )


def compare(c: Circuit, seed: int, path: Path) -> None:
    from .classical import ALGORITHMS, solve

    fig = Figure(figsize=(13, 4), layout="constrained")
    axes = fig.subplots(1, 4)
    titles = ["Random", "Bottom-left", "Greedy", "Simulated annealing"]
    for ax, method, title in zip(axes, ALGORITHMS, titles, strict=True):
        result = solve(c, seed, method)
        validate(result)
        draw(ax, result, labels=False)
        ax.set(xticks=[], yticks=[])
        ax.set_title(
            f"{title}\n{hpwl(result):,g} HPWL", color="#12354a", fontsize=13, pad=10
        )
    fig.savefig(path, dpi=135)
