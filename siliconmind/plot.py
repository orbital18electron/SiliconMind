from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from .model import Circuit
from .objective import BINS, DEFAULT, Grid, Weights, score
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


def compare(
    c: Circuit,
    seed: int,
    path: Path,
    weights: Weights = DEFAULT,
    checkpoint: Path | None = None,
    ensemble: Path | None = None,
) -> None:
    from .classical import ALGORITHMS, solve

    titles = ["Random", "Bottom-left", "Greedy", "Annealing", "Multi-objective"]
    results = [solve(c, seed, method, weights) for method in ALGORITHMS]
    if checkpoint is not None:
        from .gasa import load_guide, optimize

        if checkpoint.resolve() == path.resolve():
            raise ValueError("Use a separate plot output")
        results.append(optimize(c, seed, load_guide(checkpoint), weights)[0])
        titles.append("GASA v0.6")
    if ensemble is not None:
        from .refresh import improved, load_ensemble

        if ensemble.resolve() == path.resolve():
            raise ValueError("Use a separate plot output")
        results.append(improved(c, seed, load_ensemble(ensemble), weights)[0])
        titles.append("GASA v0.6.1")
    for result in results:
        validate(result)
    grids = [Grid(result) for result in results]
    reference = grids[0].metrics()
    maximum = max(max(g.demand) for g in grids) or 1
    fig = Figure(figsize=(2.6 * len(results), 8.5), layout="constrained")
    axes = fig.subplots(3, len(results))
    for j, (title, result, g) in enumerate(zip(titles, results, grids, strict=True)):
        values = g.metrics()
        draw(axes[0, j], result, labels=False)
        axes[0, j].set_title(
            f"{title}\n{values.hpwl:,.0f} HPWL  ·  {score(values, reference, weights):.3f} score",
            fontsize=11,
            color="#15394a",
            pad=9,
        )
        for row, (data, palette, limit, label) in enumerate(
            [
                (g.demand, "YlOrRd", maximum, f"Hotspots  {values.congestion:.3f}"),
                (g.fill, "BuGn", 1, f"Imbalance  {values.density:.1%}"),
            ],
            1,
        ):
            ax = axes[row, j]
            cells = [data[i : i + BINS] for i in range(0, len(data), BINS)]
            img = ax.imshow(
                cells,
                cmap=palette,
                vmin=0,
                vmax=limit,
                origin="lower",
                interpolation="nearest",
                extent=(0, c.width, 0, c.height),
            )
            ax.set_title(label, fontsize=11, color="#15394a")
            if j == len(results) - 1:
                fig.colorbar(img, ax=axes[row, :], shrink=0.82)
        for ax in axes[:, j]:
            ax.set(xticks=[], yticks=[])
            for spine in ax.spines.values():
                spine.set_color("#9eb7bc")
    for row, label in enumerate(["Placement", "Routing demand", "Area occupied"]):
        axes[row, 0].set_ylabel(label, fontsize=12, labelpad=12)
    fig.savefig(path, dpi=130)


def plot_learning(report: dict, path: Path) -> None:
    """Show checkpoint selection separately from held-out prediction error."""
    from matplotlib.ticker import PercentFormatter

    fig = Figure(figsize=(10, 3.8), layout="constrained")
    left, right = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1.35, 1]})
    ink = "#16324A"
    teal = "#007B73"
    for ax in (left, right):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6, labelcolor=ink)
        ax.set_axisbelow(True)
    for key, label, color in [
        ("mlp", "Cell-only network", "#AC5728"),
        ("sage", "GraphSAGE", teal),
    ]:
        run = report["training"][key]
        points = run["history"]
        left.plot(
            [p["epoch"] for p in points],
            [p["validation_mse"] for p in points],
            label=label,
            color=color,
            lw=1.8,
        )
        epoch = run["epoch"]
        left.scatter(
            epoch,
            points[epoch - 1]["validation_mse"],
            s=54,
            edgecolor="white",
            color=color,
            zorder=4,
        )
    left.set_title(
        "Validation error by epoch", loc="left", color=ink, weight="bold", pad=14
    )
    left.set_xlabel("Epoch   ·   Dots mark selected epochs", color=ink, labelpad=10)
    left.set_ylabel("Mean squared error", color=ink)
    left.grid(axis="y", color="#dee7ec")
    left.legend(frameon=False)
    summary = report["test"]["mean_mae"]["all"]
    scores = [summary[k] for k in ("sage", "mlp", "center", "no_move")]
    right.barh(
        ["GraphSAGE", "Cell-only", "Die center", "No move"],
        scores,
        color=[teal, "#AC5728", "#8399AB", "#8399AB"],
        height=0.55,
    )
    for i, v in enumerate(scores):
        right.text(v + max(scores) * 0.025, i, f"{v:.2%}", va="center", color=ink)
    right.invert_yaxis()
    right.set_xlim(0, max(scores) * 1.35 or 1)
    right.xaxis.set_major_formatter(PercentFormatter(1, 0))
    right.set_title(
        "Test error by method", loc="left", color=ink, weight="bold", pad=14
    )
    right.set_xlabel("Mean absolute error per axis", color=ink, labelpad=10)
    fig.suptitle(
        f"SiliconMind   /   Seed {report['seed']}     ·     Lower is better",
        color=ink,
        fontsize=13,
    )
    fig.savefig(path, dpi=145)


def plot_gasa(paired: list[dict[str, float]], path: Path) -> None:
    """Paired percentage changes, one mark per complete case."""
    from statistics import median

    from matplotlib.ticker import PercentFormatter

    comparisons = [
        ("multi", "Multi-objective greedy"),
        ("weighted-sa", "Fixed weighted annealing"),
        ("adaptive-sa", "Adaptive, no guidance"),
        ("guided-sa", "Guidance, fixed cooling"),
    ]
    fig = Figure(figsize=(9, 3.9), layout="constrained")
    ax = fig.subplots()
    ax.axvline(0, color="#466076", lw=1)
    for i, (method, _label) in enumerate(comparisons):
        values = sorted(s["gasa"] / s[method] - 1 for s in paired if s[method] > 0)
        if not values:
            continue
        ys = [i + (j % 5 - 2) * 0.085 for j in range(len(values))]
        ax.scatter(
            values,
            ys,
            s=25,
            c=["#007B73" if x < 0 else "#C86432" for x in values],
            alpha=0.78,
        )
        ax.scatter(
            median(values),
            i,
            s=85,
            marker="D",
            color="#152e46",
            edgecolor="white",
            zorder=4,
        )
    ax.set_yticks(range(len(comparisons)), [label for _, label in comparisons])
    ax.set_ylim(len(comparisons) - 0.5, -0.5)
    limit = max(abs(x) for x in ax.get_xlim())
    ax.set_xlim(-limit, limit)
    ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#e1e9ef")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=7)
    ax.set_title(
        "Change in weighted score with GASA", loc="left", weight="bold", pad=12
    )
    ax.set_xlabel(
        "← GASA lower                      Diamond = median                      GASA higher →",
        labelpad=10,
    )
    fig.savefig(path, dpi=145)


def plot_revision(rows: list[dict], path: Path) -> None:
    """Show paired changes on synthetic circuits, separating the two budgets."""
    from statistics import median

    from matplotlib.ticker import PercentFormatter

    fig = Figure(figsize=(10, 4.2), layout="constrained")
    axes = fig.subplots(1, 2, sharey=True, sharex=True)
    methods = ["gasa", "multi", "weighted-sa", "adaptive-sa"]
    labels = [
        "GASA v0.6",
        "Multi-objective greedy",
        "Weighted annealing",
        "Adaptive annealing",
    ]
    extreme = 0.01
    for ax, regime, title in zip(
        axes,
        ("steps", "time"),
        ("60 attempts per cell", "Equal wall time"),
        strict=True,
    ):
        cases = {}
        for r in rows:
            if (
                r["regime"] == regime
                and not r["error"]
                and not r["case"].startswith("external-")
            ):
                cases.setdefault(r["case"], {})[r["method"]] = float(r["score"])
        for i, method in enumerate(methods):
            differences = sorted(
                case["gasa-061"] / case[method] - 1
                for case in cases.values()
                if "gasa-061" in case and case.get(method, 0) > 0
            )
            if not differences:
                continue
            extreme = max(extreme, max(abs(x) for x in differences))
            ax.scatter(
                differences,
                [i + ((k % 7) - 3) * 0.075 for k in range(len(differences))],
                s=14,
                alpha=0.7,
                c=["#087c70" if x < 0 else "#ba562b" for x in differences],
            )
            ax.scatter(
                median(differences),
                i,
                marker="D",
                color="#17314d",
                edgecolor="white",
                s=78,
                zorder=4,
            )
        ax.axvline(0, color="#687987", zorder=0)
        ax.set_title(title, color="#17314d", weight="bold")
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#e2eaee")
        ax.tick_params(length=0, pad=7)
        ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
        ax.spines[:].set_visible(False)
    axes[0].set(
        xlim=(-1.08 * extreme, 1.08 * extreme),
        ylim=(3.5, -0.5),
        yticks=range(4),
        yticklabels=labels,
    )
    fig.suptitle(
        "GASA v0.6.1   /   Change in weighted score on synthetic circuits",
        fontsize=14,
        color="#17314d",
    )
    fig.supxlabel(
        "← Lower with v0.6.1          ◆  Paired median          Higher with v0.6.1 →",
        fontsize=11,
        color="#17314d",
    )
    fig.savefig(path, dpi=150)


def plot_ablation(effects: dict, path: Path) -> None:
    """Draw paired score improvements with circuit-level uncertainty."""
    from matplotlib.ticker import PercentFormatter

    names = {
        "full": "Move ranking vs displacement GASA",
        "adaptive-sa": "Move ranking vs adaptive SA",
        "weighted-sa": "Move ranking vs weighted SA",
        "multi": "Move ranking vs multi-objective greedy",
        "first": "Move ranking vs first legal candidate",
        "local": "Move ranking vs feature-only model",
        "exact": "Move ranking vs exact scoring",
        "mechanics": "Random targets + retries vs adaptive SA",
        "guidance": "Full GASA vs random targets + retries",
        "combined": "Full GASA vs adaptive SA",
        "retry_random": "Six tries vs one  ·  random targets",
        "retry_learned": "Six tries vs one  ·  learned targets",
        "direction": "Learned vs randomized direction",
        "ungated_guidance": "Learned vs random targets  ·  gate off",
        "ensemble": "Three models vs one  ·  gate off",
        "refresh": "Quarterly vs initial predictions",
        "confidence": "Confidence gate on vs off",
    }
    if "gasa-063" in effects:
        names = {
            "gasa-063": "v0.6.3 move ranking",
            "adaptive-sa": "Adaptive SA",
            "weighted-sa": "Weighted SA",
            "multi": "Multi-objective greedy",
            "indexed-sa": "Indexed adaptive SA",
            "single-group": "One group per prediction",
            "always": "Guidance on every relocation",
            "width-2": "Two candidates",
            "width-3": "Three candidates",
            "width-4": "Four candidates",
        }
        names = {k: "v0.6.4 vs " + v for k, v in names.items()}
    keys = [k for k in names if k in effects]
    fig = Figure(figsize=(10, 1.7 + 0.48 * len(keys)), layout="constrained")
    ax = fig.subplots()
    ax.set_title(
        "GASA   /   Mean paired score improvement",
        loc="left",
        pad=16,
        color="#132e48",
        weight="bold",
        fontsize=14,
    )
    ax.axvline(0, color="#66778c", ls="--", lw=1)
    for i, k in enumerate(keys):
        value = effects[k]["improvement_pct"]
        low, high = effects[k]["interval"]
        color = "#086b68" if i < 3 else "#385e9b"
        ax.hlines(i, low, high, colors=color, lw=2)
        ax.scatter(value, i, color=color, s=55, zorder=3)
        ax.text(
            1.02,
            i,
            f"{value:+.2f}%",
            transform=ax.get_yaxis_transform(),
            color=color,
            va="center",
            weight="bold",
        )
    ax.set_yticks(range(len(keys)), [names[k] for k in keys])
    ax.set_ylim(len(keys) - 0.5, -0.5)
    ax.xaxis.set_major_formatter(PercentFormatter(xmax=100, decimals=1))
    ax.grid(axis="x", alpha=0.15)
    ax.tick_params(length=0, pad=9)
    ax.spines[:].set_visible(False)
    ax.set_xlabel(
        "Positive favors the first method   •   Lines show 95% bootstrap intervals",
        labelpad=12,
    )
    fig.savefig(path, dpi=150, bbox_inches="tight")
