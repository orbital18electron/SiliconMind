"""Matched single-cell counterfactuals measured with post-repair OpenROAD STA."""

import json
import shutil
import subprocess
from dataclasses import replace
from random import Random

from . import closure
from .efficient import SpatialIndex
from .hybrid import SETUP_MARGIN
from .model import Circuit
from .netlist import digest
from .openroad import PLATFORM, SCRIPT, write_origins
from .placement import validate
from .timing import critical_cells


def candidates(c, report, seed):
    rng = Random(seed)
    ids = [i for i, flag in enumerate(critical_cells(report, len(c.macros))) if flag]
    rng.shuffle(ids)
    index = SpatialIndex(c)
    for i in ids:
        for _ in range(10):
            moves, _ = index.sample(c, c.macros[i], rng, 3)
            if len(moves) == 3:
                return i, moves
    raise ValueError("No critical cell with three legal alternatives")


def prepare(output, source, binary, platform, jobs):
    data = json.loads((source / "summary.json").read_text())
    cfg = data["settings"]
    if (
        jobs < 1
        or not data["rows"]
        or cfg.get("setup_margin_ns") != SETUP_MARGIN
        or cfg["closure"] != digest(closure.CLOSE)
        or cfg["flow"] != digest(SCRIPT)
        or cfg["platform"] != {k: digest(platform / k) for k in PLATFORM}
    ):
        raise ValueError("Expected matching v0.9.3 training flow and positive jobs")
    output.mkdir(parents=True)
    rows = []
    for j, row in enumerate(data["rows"]):
        d = source / row["folder"]
        if d.resolve().parent != source.resolve():
            raise ValueError("Invalid training directory")
        c = Circuit.load(d / "placement.json")
        seed = 94000 + j
        i, moves = candidates(c, (d / "setup.rpt").read_text(), seed)
        for k, m in enumerate(moves):
            folder = output / f"move-{j}-{k}"
            folder.mkdir()
            for name in ("chip.v", "geometry.tcl", "constraints.sdc", "pins.tcl"):
                shutil.copyfile(d / name, folder / name)
            alt = replace(c, macros=c.macros[:i] + (m,) + c.macros[i + 1 :])
            validate(alt)
            write_origins(folder, alt)
            rows.append(
                {
                    "folder": folder.name,
                    "start": d.name,
                    "design": row["design"],
                    "seed": seed,
                    "cell": i,
                    "x": m.x,
                    "y": m.y,
                }
            )
    cfg.update(
        source=digest(source / "summary.json"),
        version=subprocess.check_output([binary, "-version"], text=True).strip(),
    )
    closure.evaluate(output, rows, binary, platform, jobs, margin=SETUP_MARGIN)
    (output / "summary.json").write_text(
        json.dumps({"settings": cfg, "rows": rows}, indent=2)
    )
