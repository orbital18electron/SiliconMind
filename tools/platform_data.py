"""Rebuild public examples with the v0.6.3 quality checkpoint and Python 3.11."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from siliconmind.model import Circuit
from siliconmind.objective import Grid
from siliconmind.placement import validate


def run(*args):
    subprocess.run([Path(sys.executable).with_name("siliconmind"), *args], check=True)


def sample(folder, checkpoint, mode, count):
    source = folder / f"{mode}.json"
    run("generate", source, "--macros", str(count), "--mode", mode, "--seed", "7")
    circuit = Circuit.load(source)
    results = {}
    for algorithm in ("random", "greedy", "anneal", "multi", "gasa-064"):
        out = folder / f"{mode}-{algorithm}.json"
        extra = ["--checkpoint", checkpoint] if algorithm == "gasa-064" else []
        run("place", source, out, "--seed", "42", "--algorithm", algorithm, *extra)
        layout = Circuit.load(out)
        validate(layout)
        assert layout.nets == circuit.nets
        grid = Grid(layout)
        results[algorithm] = {
            "xy": [m.origin for m in layout.macros],
            "metrics": grid.metrics(),
            "demand": grid.demand,
            "fill": grid.fill,
        }
    return {
        "width": circuit.width,
        "height": circuit.height,
        "cells": [[m.width, m.height] for m in circuit.macros],
        "nets": [[int(p.macro[1:]) for p in n.pins] for n in circuit.nets],
        "results": results,
    }


def main():
    checkpoint = Path("runs/v063-graph/quality.json")
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    if digest != "0c5bce6b61d7ac6d10b78cd00279cd8b575b3506abb876d9c6816f03c5b139fc":
        raise ValueError("Expected the original v0.6.4 study checkpoint")
    with TemporaryDirectory(dir="runs") as work:
        data = {
            m: sample(Path(work), checkpoint, m, n)
            for m, n in [("hierarchical", 24), ("clustered", 48), ("random", 64)]
        }
    Path("platform/examples.json").write_text(
        json.dumps(data, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    main()
