"""Collect matched decisions from timing-weighted repair-hybrid trajectories."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from random import Random

from . import closure, hybrid
from .classical import refine
from .directed import initial
from .netlist import digest, parse_yosys
from .objective import DEFAULT
from .openroad import PLATFORM, SCRIPT, emit, route
from .timing import path_weights, weighted

STAGES = (0.1, 0.45, 0.8)
SEEDS = tuple(range(961, 969))


def collect(c, priority, seed):
    """Tap three-way proposals without changing the hybrid's RNG or choice."""
    ctrl = hybrid.Guided(
        Random(seed + 2), Random(seed + 3), True, {}, model=priority, next_refresh=1
    )
    frames = []

    def tap(fraction, src, moves, layout):
        if len(frames) < len(STAGES) and fraction >= STAGES[len(frames)]:
            frames.append(
                (fraction, replace(c, macros=tuple(layout.values())), src, moves)
            )

    ctrl.capture = tap
    result = refine(c, seed + 1, True, weights=DEFAULT, controller=ctrl)
    return result, frames


def prepare(output, source, design, binary, platform, jobs):
    import torch

    from . import repair_model
    from .directed_sage import library, topology

    torch.set_num_threads(1)
    data = json.loads((source / "summary.json").read_text())
    cfg = data["settings"]
    paths = {k: Path(v) for k, v in design}
    if (
        jobs < 1
        or len(paths) != len(design)
        or {k: digest(v) for k, v in paths.items()} != cfg["designs"]
        or cfg["closure"] != digest(closure.CLOSE)
        or cfg["flow"] != digest(SCRIPT)
        or cfg["setup_margin_ns"] != hybrid.SETUP_MARGIN
        or cfg["platform"] != {k: digest(platform / k) for k in PLATFORM}
    ):
        raise ValueError("Expected matching v0.9.3 training inputs and positive jobs")
    lib = library(platform / PLATFORM[2])
    guide = repair_model.train(source, data["rows"], lib)
    output.mkdir(parents=True)
    rows = []
    for name, path in paths.items():
        c, meta = parse_yosys(path, platform / PLATFORM[1], name)
        module = json.loads(path.read_text())["modules"][name]
        home = output / (name + "-estimate")
        home.mkdir()
        emit(home, module, initial(c, 901), 1.0)
        route(str(binary.absolute()), platform, home, "estimate")
        sta = path_weights((home / "critical.rpt").read_text(), meta["signal_bit_ids"])
        topo = topology((home / "chip.v").read_text(), c, lib)
        for seed in SEEDS:
            start = initial(c, seed)
            scores = repair_model.infer(guide, start, topo)[0]
            _, frames = collect(
                weighted(start, sta), hybrid.priorities(start, sta, scores), seed
            )
            if len(frames) != len(STAGES):
                raise ValueError(f"Missing live choices for {name}-{seed}")
            for phase, (fraction, frame, src, moves) in enumerate(frames):
                group = f"{name}-{seed}-{phase}"
                frame.save(output / (group + ".json"))
                idx = frame.macros.index(src)
                for k, m in enumerate(moves):
                    folder = output / f"{group}-{k}"
                    folder.mkdir()
                    emit(
                        folder,
                        module,
                        replace(
                            frame,
                            macros=frame.macros[:idx] + (m,) + frame.macros[idx + 1 :],
                        ),
                        1.0,
                    )
                    rows.append(
                        {
                            "folder": folder.name,
                            "design": name,
                            "start": group,
                            "seed": seed,
                            "phase": phase,
                            "fraction": fraction,
                            "cell": idx,
                            "x": m.x,
                            "y": m.y,
                        }
                    )
        print(name, len(rows), flush=True)
    cfg.update(
        source=digest(source / "summary.json"),
        seeds=SEEDS,
        stages=STAGES,
        version=subprocess.check_output([binary, "-version"], text=True).strip(),
    )
    (output / "inputs.json").write_text(
        json.dumps({"settings": cfg, "rows": rows}, indent=2)
    )
    closure.evaluate(output, rows, binary, platform, jobs, margin=hybrid.SETUP_MARGIN)
    (output / "summary.json").write_text(
        json.dumps({"settings": cfg, "rows": rows}, indent=2)
    )
