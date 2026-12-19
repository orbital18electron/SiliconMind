"""Estimate paired effects, keeping repeated starts together by circuit."""

import csv
import json
from collections import defaultdict
from statistics import mean, median

import numpy as np

from .generate import MODES

CONTRASTS = {
    **{
        m: (m, "gasa-063")
        for m in (
            "full",
            "adaptive-sa",
            "weighted-sa",
            "multi",
            "first",
            "local",
            "exact",
        )
    },
    "mechanics": ("adaptive-sa", "random-6"),
    "guidance": ("random-6", "full"),
    "combined": ("adaptive-sa", "full"),
    "retry_random": ("random-1", "random-6"),
    "retry_learned": ("learned-1", "full"),
    "direction": ("rotated", "full"),
    "ungated_guidance": ("random-6", "ensemble-open"),
    "ensemble": ("single-open", "ensemble-open"),
    "refresh": ("static", "full"),
    "confidence": ("ensemble-open", "full"),
}


def effect(pairs, base, variant, *, bootstrap=True):
    by_case = defaultdict(list)
    for (case, _), rows in pairs.items():
        a, b = (float(rows[m]["score"]) for m in (base, variant))
        if a <= 0:
            raise ValueError("Relative change needs a positive baseline score")
        by_case[case].append(100 * (a - b) / a)
    values = [v for group in by_case.values() for v in group]
    means = np.array([mean(group) for group in by_case.values()])
    result = {
        "baseline": base,
        "variant": variant,
        "pairs": len(values),
        "wins": sum(v > 1e-10 for v in values),
        "ties": sum(abs(v) <= 1e-10 for v in values),
        "improvement_pct": float(means.mean()),
        "median_pct": median(values),
    }
    if bootstrap:
        rng = np.random.default_rng(620)
        estimates = rng.choice(means, size=(10000, len(means))).mean(axis=1)
        result["interval"] = np.percentile(estimates, [2.5, 97.5]).tolist()
    else:
        result["by_case"] = {k: mean(v) for k, v in by_case.items()}
    return result


def summarize(output):
    settings = json.loads((output / "settings.json").read_text())
    methods = settings["methods"]
    pairs = defaultdict(dict)
    with (output / "results.csv").open() as stream:
        for row in csv.DictReader(stream):
            group = pairs[row["case"], row["seed"]]
            if row["error"] or row["method"] in group:
                raise ValueError("Failed or duplicate run")
            group[row["method"]] = row
    expected = len(settings["sizes"]) * len(MODES) * settings["trials"] + len(
        settings["external"]
    )
    if len(pairs) != expected * settings["starts"] or any(
        set(p) != set(methods) for p in pairs.values()
    ):
        raise ValueError("Incomplete ablation")
    report = {}
    for label in ("synthetic", "external"):
        subset = {
            k: v
            for k, v in pairs.items()
            if k[0].startswith("external-") == (label == "external")
        }
        if not subset:
            continue
        comparisons = CONTRASTS
        if "gasa-064" in methods:
            comparisons = {m: (m, "gasa-064") for m in methods if m != "gasa-064"}
        contrasts = {
            k: effect(subset, a, b, bootstrap=label == "synthetic")
            for k, (a, b) in comparisons.items()
            if a in methods
            and b in methods
            and (b in ("gasa-063", "gasa-064") or "quality" not in settings)
        }
        metrics = {}
        for method in methods:
            rows = [p[method] for p in subset.values()]
            metrics[method] = {
                k: mean(float(r[k]) for r in rows)
                for k in (
                    "score",
                    "attempts",
                    "ms",
                    "hpwl",
                    "congestion",
                    "density",
                    "guided",
                    "guided_legal",
                    "guided_accepted",
                    "probes",
                )
            }
        report[label] = {"effects": contrasts, "means": metrics}
        for key, r in contrasts.items():
            print(
                label,
                key,
                round(r["improvement_pct"], 3),
                "%",
                r["wins"],
                "/",
                r["pairs"],
            )
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    from .plot import plot_ablation

    plot_ablation(report["synthetic"]["effects"], output / "effects.png")
    return report
