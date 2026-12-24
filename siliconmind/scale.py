"""Compare matched global-route studies across placement budgets."""

import csv
import json
import math
import platform
from statistics import fmean

from . import directed

METHODS = ("timing-sa", "repair-hybrid", "rank-sage", "residual-sage", "live-sage")
MATCH = (
    "designs",
    "seeds",
    "labels",
    "training",
    "model_hashes",
    "flow",
    "closure",
    "version",
    "platform",
    "clock_ns",
    "setup_margin_ns",
    "hold_guard_ns",
    "estimate_seed",
)


def budgets(values):
    if (
        len(set(values)) < 2
        or len(set(values)) != len(values)
        or any(not math.isfinite(v) or v <= 0 for v in values)
    ):
        raise ValueError("Supply at least two distinct positive finite budgets")
    return sorted(values)


def combine(studies, methods=METHODS):
    """Require complete paired blocks and identical inputs, models and flow."""
    seconds = budgets([study["settings"]["seconds"] for study in studies])
    settings = []
    rows = []
    comparison = []
    baseline = {}
    for study in sorted(studies, key=lambda d: d["settings"]["seconds"]):
        cfg, runs = study["settings"], study["rows"]
        t = cfg["seconds"]
        if cfg["stage"] != "post_global_repair" or set(cfg["labels"]) != set(methods):
            raise ValueError("Expected all requested methods after global repair")
        if settings and any(cfg[k] != settings[0][k] for k in MATCH):
            raise ValueError("Benchmark inputs, models or flow differ across budgets")
        expected = {
            (d, s, m) for d in cfg["designs"] for s in cfg["seeds"] for m in methods
        }
        keys = {(r["design"], r["seed"], r["method"]) for r in runs}
        if (
            not expected
            or keys != expected
            or len(keys) != len(runs)
            or any(
                "error" in r
                or not t * 0.98 <= r["elapsed_s"] <= t * 1.02
                or not r["attempts"]
                for r in runs
            )
        ):
            raise ValueError("Incomplete, duplicated or mistimed placement block")
        current = {(r["design"], r["seed"], r["method"]): r["setup_ns"] for r in runs}
        if not baseline:
            baseline = current
        settings.append(cfg)
        rows.extend(dict(r, budget_s=t) for r in runs)
        for method in methods:
            part = [r for r in runs if r["method"] == method]
            comparison.append(
                {
                    "method": method,
                    "gain_vs_shortest": directed.paired_effect(
                        [
                            [
                                1000 * (current[d, s, method] - baseline[d, s, method])
                                for s in cfg["seeds"]
                            ]
                            for d in cfg["designs"]
                        ]
                    )
                    if t != seconds[0]
                    else None,
                    "budget_s": t,
                    "setup_ps": 1000 * fmean(r["setup_ns"] for r in part),
                    "hold_ps": 1000 * fmean(r["hold_ns"] for r in part),
                    "wire_um": fmean(r["wire_um"] for r in part),
                    "attempts": fmean(r["attempts"] for r in part),
                    "closed": sum(
                        r["setup_ns"] >= 0 and r["hold_ns"] >= 0 and not r["overflow"]
                        for r in part
                    ),
                    "count": len(part),
                }
            )
    return {
        "seconds": seconds,
        "budgets": settings,
        "rows": rows,
        "comparison": comparison,
    }


def read_studies(output, methods=METHODS):
    studies = []
    for path in output.glob("*/summary.json"):
        study = json.loads(path.read_text())
        if path.parent.name != str(float(study["settings"]["seconds"])):
            raise ValueError("Budget folder does not match settings")
        studies.append(study)
    result = combine(studies, methods)
    manifest = output / "environment.json"
    if manifest.exists():
        result["environment"] = json.loads(manifest.read_text())
        if result["environment"]["seconds"] != result["seconds"]:
            raise ValueError("Missing or unexpected runtime budget")
    return result


def write_report(output, result):
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result["rows"][0]))
        writer.writeheader()
        writer.writerows(result["rows"])
    (output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False))


def report(output):
    write_report(output, read_studies(output))


def initialize(output, seconds):
    times = budgets(seconds)
    output.mkdir(parents=True)
    (output / "environment.json").write_text(
        json.dumps(
            {
                "seconds": times,
                "system": platform.platform(),
                "cpu": platform.processor(),
                "python": platform.python_version(),
                "timer": "perf_counter",
                "threads": 1,
            },
            indent=2,
        )
    )
    return times


def benchmark(output, seconds, **kwargs):
    for t in initialize(output, seconds):
        directed.benchmark(output / str(float(t)), seconds=t, **kwargs)
    report(output)
