"""Paired post-global-route repair and detailed timing validation."""

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .netlist import digest
from .openroad import PLATFORM, SCRIPT, global_metrics, measure, route

CLOSE = SCRIPT.with_name("closure.tcl")
EXTRACT = SCRIPT.with_name("extract.tcl")


LEGACY_CLOSE = "40867a7bb31aadc54a10e4ed581b56bdbf4e53db7d466e7ba6e51ec4e757d520"


def run_phase(folder, binary, platform, detail=False, *, margin=0.0):
    home = folder / ("detail" if detail else "closed")
    home.mkdir()
    script = EXTRACT if detail else CLOSE
    with (home / "openroad.log").open("w") as log:
        subprocess.run(
            [
                str(Path(binary).absolute()),
                "-no_init",
                "-exit",
                "-threads",
                "1",
                str(script.resolve()),
            ],
            cwd=home,
            env={
                **os.environ,
                "SM_PLATFORM": str(platform.resolve()),
                "SM_SETUP_MARGIN": str(margin),
            },
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=1200,
            check=True,
        )
    if detail:
        return measure(home)
    result = global_metrics(home)
    pre, marker, _ = (home / "openroad.log").read_text().partition("SM_REPAIR")
    if not marker or "SM_BEFORE" not in pre:
        raise ValueError("Missing repair markers")
    for key, tag in (("setup", "max"), ("hold", "min")):
        match = re.search(rf"^worst slack {tag} ([-.\d]+)$", pre, re.MULTILINE)
        if not match:
            raise ValueError("Missing pre-repair slack")
        result["before_" + key + "_ns"] = float(match[1])
    return result


def process(output, rows, worker, jobs):
    with ThreadPoolExecutor(jobs) as pool:
        tasks = {pool.submit(worker, output / r["folder"]): r for r in rows}
        for future in as_completed(tasks):
            row = tasks[future]
            try:
                row.update(future.result())
            except (ValueError, OSError, subprocess.SubprocessError) as e:
                row["error"] = str(e)
            (output / row["folder"] / "metrics.json").write_text(
                json.dumps(row, indent=2)
            )
            print(row["folder"], row.get("error", row.get("setup_ns")), flush=True)
    if any("error" in r for r in rows):
        raise ValueError("Failed runs recorded in metrics.json")


def prepare(output, source, binary, platform, jobs, *, expand=None, margin=0.0):
    data = json.loads((source / "summary.json").read_text())
    cfg = data["settings"]
    if not data["rows"] or jobs < 1:
        raise ValueError("Expected training rows and positive job count")
    if cfg["flow"] != digest(SCRIPT) or cfg["platform"] != {
        k: digest(platform / k) for k in PLATFORM
    }:
        raise ValueError("Training flow mismatch")
    output.mkdir(parents=True)
    rows = []
    for r in data["rows"]:
        if Path(r["folder"]).name != r["folder"] or r["folder"] in (".", ".."):
            raise ValueError("Invalid run name")
        folder = output / r["folder"]
        folder.mkdir()
        for f in (
            "chip.v",
            "constraints.sdc",
            "pins.tcl",
            "geometry.tcl",
            "placement.json",
            "global.def",
        ):
            shutil.copyfile(source / folder.name / f, folder / f)
        rows.append({"folder": folder.name, "design": r["design"]})

    if expand:
        from .hybrid import augment

        augment(output, rows, cfg, expand, binary, platform, jobs)
    cfg["setup_margin_ns"] = margin

    def close(folder):
        metrics = run_phase(folder, binary, platform, margin=margin)
        for f in ("setup.rpt", "hold.rpt"):
            shutil.copyfile(folder / "closed" / f, folder / f)
        return metrics

    process(output, rows, close, jobs)
    cfg["closure"] = digest(CLOSE)
    cfg["source"] = digest(source / "summary.json")
    (output / "summary.json").write_text(
        json.dumps({"settings": cfg, "rows": rows}, indent=2)
    )


def evaluate(output, rows, binary, platform, jobs, *, margin=0.0):
    def repair(folder):
        first = route(str(Path(binary).absolute()), platform, folder, "global_repair")
        final = run_phase(folder, binary, platform, margin=margin)
        final["original_setup_ns"] = first["setup_ns"]
        final["original_hold_ns"] = first["hold_ns"]
        final["original_overflow"] = first["overflow"]
        return final

    process(output, rows, repair, jobs)


def detail(output, design, binary, platform, jobs):
    """Select design/seed pairs only. Every method must be included."""
    import csv

    data = json.loads((output / "summary.json").read_text())
    config = data["settings"]
    if config.get("closure") not in (digest(CLOSE), LEGACY_CLOSE) or config[
        "platform"
    ] != {n: digest(platform / n) for n in PLATFORM}:
        raise ValueError("Mismatched closure flow or platform")
    if not design or jobs < 1:
        raise ValueError("Expected detailed cases and positive job count")
    selected = []
    for name, seed in design:
        found = [
            r
            for r in data["rows"]
            if r["design"] == name and seed in ("all", str(r["seed"]))
        ]
        if not found or any(r in selected for r in found):
            raise ValueError("Unknown or repeated design/seed")
        for current in {r["seed"] for r in found}:
            part = [r for r in found if r["seed"] == current]
            if len(part) != len(config["labels"]) or {r["method"] for r in part} != set(
                config["labels"]
            ):
                raise ValueError("Incomplete method set in detailed case")
        selected.extend(found)

    def extract(row):
        folder = output / row["folder"]
        if folder.resolve().parent != output.resolve():
            raise ValueError("Invalid run directory")
        dest = folder / "detail"
        if not dest.exists():
            metrics = run_phase(folder, binary, platform, True)
        else:
            metrics = measure(dest)
        return {
            **{k: row[k] for k in ("folder", "design", "seed", "method")},
            "global_setup_ns": row["setup_ns"],
            "global_hold_ns": row["hold_ns"],
            **metrics,
        }

    with ThreadPoolExecutor(jobs) as pool:
        futures = {pool.submit(extract, r): r for r in selected}
        for task in as_completed(futures):
            print(futures[task]["folder"], task.result()["setup_ns"], flush=True)
    rows = [f.result() for f in futures]
    with (output / "detail.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (output / "detail.json").write_text(
        json.dumps({"flow": digest(EXTRACT), "rows": rows}, indent=2)
    )
