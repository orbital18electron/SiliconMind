from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from .model import Circuit
from .placement import hpwl, net_points, validate


def render(c: Circuit, path: Path) -> None:
    validate(c)
    fig = Figure(figsize=(8, 8), layout="constrained")
    ax = fig.subplots()
    ax.set(xlim=(0, c.width), ylim=(0, c.height), aspect="equal", facecolor="#f0f5fa")
    ax.set_title(
        f"SiliconMind    /    {len(c.macros)} macros    ·    {len(c.nets)} nets    ·    HPWL {hpwl(c):,.2f}",
        loc="left",
        pad=16,
    )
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
        if len(c.macros) <= 48:
            ax.text(
                x + m.width / 2,
                y + m.height / 2,
                m.name,
                ha="center",
                va="center",
                color="white",
                fontsize=8,
            )
    ax.set_xlabel("Die coordinates   /   Lines show connectivity only", labelpad=12)
    fig.savefig(path, dpi=160)
