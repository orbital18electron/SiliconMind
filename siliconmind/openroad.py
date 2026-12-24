"""Run OpenROAD on mapped Nangate45 circuits, preserving Yosys pin connectivity."""

import csv
import json
import math
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from platform import machine

from .classical import refine
from .efficient import efficient
from .gasa import optimize
from .model import Circuit
from .moves import ranked
from .netlist import digest, parse_yosys
from .objective import DEFAULT, Grid, score
from .placement import place, validate


def identifier(value):
    if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", value):
        raise ValueError(f"Unsupported Verilog identifier {value!r}")
    return value


def verilog(module, circuit):
    """Scalarize top-level ports and use stable aliases for Yosys-generated names."""
    wires = {}
    decl = []
    mapping = {}
    for name, port in module["ports"].items():
        direction = port["direction"]
        if direction not in ("input", "output"):
            raise ValueError("Expected directed ports")
        for i, bit in enumerate(port["bits"]):
            if type(bit) != int or bit < 0 or bit in wires:
                raise ValueError("Aliased or constant top ports are unsupported")
            alias = f"p{bit}"
            wires[bit] = alias
            decl.append(f"{direction} {alias};")
            mapping[alias] = [name, i]
    if (
        "clk" not in module["ports"]
        or len(module["ports"]["clk"]["bits"]) != 1
        or module["ports"]["clk"]["direction"] != "input"
    ):
        raise ValueError("Expected one scalar clk input")
    clock = wires[module["ports"]["clk"]["bits"][0]]
    text = ["module chip(" + ", ".join(wires.values()) + ");", *decl]
    instances = []
    names = {}
    for i, m in enumerate(circuit.macros):
        cell = module["cells"][m.name]
        pins = []
        for pin, bits in cell["connections"].items():
            if len(bits) != 1 or type(bits[0]) != int or bits[0] < 0:
                raise ValueError(
                    "Expected scalar mapped pins without literal constants"
                )
            bit = bits[0]
            if bit not in wires:
                wires[bit] = f"n{bit}"
                text.append(f"wire n{bit};")
            pins.append(f".{identifier(pin)}({wires[bit]})")
        names[f"u{i}"] = m.name
        instances.append(f"{identifier(cell['type'])} u{i} (" + ", ".join(pins) + ");")
    return (
        "\n".join([*text, *instances, "endmodule", ""]),
        clock,
        {"cells": names, "ports": mapping},
    )


def emit(folder: Path, module, c: Circuit, period: float):
    validate(c)
    source, clock, aliases = verilog(module, c)
    (folder / "chip.v").write_text(source)
    (folder / "aliases.json").write_text(json.dumps(aliases, indent=2))
    (
        folder / "constraints.sdc"
    ).write_text(f"""create_clock -period {period} -name core [get_ports {clock}]
set_clock_uncertainty -setup 0.03 [get_clocks core]
set_clock_uncertainty -hold 0.01 [get_clocks core]
set_input_delay -max 0.10 -clock core [all_inputs -no_clock]
set_input_delay -min 0.05 -clock core [all_inputs -no_clock]
set_input_transition 0.05 [all_inputs]
set_output_delay -max 0.10 -clock core [all_outputs]
set_output_delay -min -0.02 -clock core [all_outputs]
set_load 5.0 [all_outputs]
""")
    # Nanometres to Nangate45 DBU. Leave a margin for I/O and round core up to whole sites.
    x, y = 1900, 2800
    w, h = ceil(c.width / 190) * 190, ceil(c.height / 1400) * 1400
    lines = [
        f"set die {{0 0 {(w + 2 * x) / 1000} {(h + 2 * y) / 1000}}}",
        f"set core {{1.9 2.8 {(x + w) / 1000} {(y + h) / 1000}}}",
    ]
    (folder / "geometry.tcl").write_text("\n".join(lines) + "\n")
    pins = []
    for direction, xpos in (("input", 0.07), ("output", (w + 2 * x) / 1000 - 0.07)):
        names = [
            a
            for a, (n, _) in aliases["ports"].items()
            if module["ports"][n]["direction"] == direction
        ]
        spacing = (h + 2 * y - 2800) // (len(names) + 1) // 280
        if spacing < 2:
            raise ValueError("Insufficient metal5 tracks for I/O pins")
        for i, alias in enumerate(names, 1):
            ypos = (1470 + 280 * i * spacing) / 1000
            pins.append(
                f"place_pin -pin_name {alias} -layer metal5 -location {{{xpos:.3f} {ypos:.3f}}} -force_to_die_boundary"
            )
    (folder / "pins.tcl").write_text("\n".join(pins) + "\n")
    write_origins(folder, c)


def write_origins(folder, c):
    """Export a placement using the fixed core offset and two DBU per nm."""
    x, y = 1900, 2800
    (folder / "origins.txt").write_text(
        "".join(
            f"u{i} {2 * (x + m.origin[0])} {2 * (y + m.origin[1])}\n"
            for i, m in enumerate(c.macros)
        )
    )


PLATFORM = (
    "NangateOpenCellLibrary.tech.lef",
    "NangateOpenCellLibrary.macro.lef",
    "NangateOpenCellLibrary_typical.lib",
    "make_tracks.tcl",
    "setRC.tcl",
    "rcx_patterns.rules",
)
METHODS = (
    "random",
    "multi",
    "weighted-sa",
    "adaptive-sa",
    "indexed-sa",
    "gasa-063",
    "gasa-064",
)
SCRIPT = Path(__file__).with_name("route.tcl")


def measure(folder):
    log = (folder / "openroad.log").read_text()
    if "SM_COMPLETE" not in log or "[ERROR" in log:
        raise ValueError("Incomplete OpenROAD flow")

    def last(pattern):
        values = re.findall(pattern, log, re.MULTILINE)
        if not values:
            raise ValueError(f"Missing OpenROAD metric {pattern}")
        return float(values[-1])

    layers = {
        k: float(v)
        for k, v in re.findall(r"^(metal\d+)\s+([.\d]+)um\s+\d+%", log, re.MULTILINE)
    }
    if (
        not layers
        or not (folder / "routed.spef").stat().st_size
        or not (folder / "routed.def").stat().st_size
    ):
        raise ValueError("Missing detailed routing or SPEF")
    if last(r"Found (\d+) partially unannotated drivers") != 0:
        raise ValueError("Partial timing annotation")
    # Unused complementary outputs can have a DEF net with a driver alone.
    missing = int(last(r"Found (\d+) unannotated drivers"))
    if missing:
        lines = log.split(" unannotated drivers.\n", 1)[-1].splitlines()[:missing]
        # OpenSTA prints a top input as pN. DEF represents it as ( PIN pN ).
        ports = {
            ("PIN", line.strip())
            for line in lines
            if re.fullmatch(r"p\d+", line.strip())
        }
        drivers = ports | {
            tuple(line.strip().split("/"))
            for line in lines
            if ("PIN", line.strip()) not in ports
        }
        if len(drivers) != missing or any(len(pin) != 2 for pin in drivers):
            raise ValueError("Invalid driver report")
        nets = (
            (folder / "routed.def")
            .read_text()
            .partition("\nNETS ")[2]
            .partition("END NETS")[0]
        )
        if not nets:
            raise ValueError("Missing DEF nets")
        for net in nets.split(";"):
            pins = re.findall(r"\( (\w+) (\w+) \)", net.partition("+")[0])
            if len(pins) == 1:
                ports.discard(pins[0])
            if len(pins) > 1 and drivers.intersection(pins):
                raise ValueError("Unannotated connected driver")
        if ports:
            raise ValueError("Missing unannotated port in DEF")
    result = {
        "wire_um": round(sum(layers.values()), 2),
        "vias": int(last(r"Total number of vias = (\d+)")),
        "drc": int(last(r"Number of violations = (\d+)")),
        "extracted": int(last(r"Extract (\d+) nets")),
        "unannotated": missing,
    }
    for name, tag in (("setup", "max"), ("hold", "min")):
        if "Startpoint:" not in (folder / (name + ".rpt")).read_text():
            raise ValueError("Missing timing path")
        result[name + "_ns"] = last(rf"^worst slack {tag} ([-.\d]+)$")
        result[name + "_tns_ns"] = last(rf"^tns {tag} ([-.\d]+)$")
    return result


def route(binary, platform, folder, phase="route"):
    with (folder / "openroad.log").open("w") as log:
        subprocess.run(
            [binary, "-no_init", "-exit", "-threads", "1", str(SCRIPT.resolve())],
            env={
                **os.environ,
                "SM_PHASE": phase,
                "SM_PLATFORM": str(platform.resolve()),
            },
            cwd=folder,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=300,
            check=True,
        )
    if phase == "global_repair":
        return global_metrics(folder)
    if phase != "estimate":
        return measure(folder)


def placement(c, seed, method, model, steps):
    if method in ("indexed-sa", "gasa-064"):
        return efficient(
            c, seed, None if method == "indexed-sa" else model, steps_per_macro=steps
        )[0]
    if method == "gasa-063":
        return ranked(c, seed, model, steps_per_macro=steps)[0]
    if method in ("weighted-sa", "adaptive-sa"):
        return optimize(c, seed, None, variant=method, steps_per_macro=steps)[0]
    if method == "multi":
        return refine(place(c, seed), seed + 1, False, steps, weights=DEFAULT)
    if method == "random":
        return place(c, seed)
    raise ValueError("Unsupported placement method")


def study(
    output,
    designs,
    platform,
    binary,
    checkpoint,
    methods=METHODS,
    seeds=(42, 43, 44),
    steps=60,
    period=1.0,
    jobs=1,
):
    if (
        not math.isfinite(period)
        or period <= 0
        or steps < 1
        or jobs < 1
        or len(set(methods)) != len(methods)
        or not methods
        or not set(methods) <= set(METHODS)
        or len(set(seeds)) != len(seeds)
        or not seeds
    ):
        raise ValueError(
            "Expected unique methods and seeds, positive period, steps and jobs"
        )
    exe = shutil.which(str(binary))
    if not exe:
        raise ValueError("OpenROAD not found. Supply --binary or put openroad on PATH")
    exe = str(Path(exe).absolute())
    version = subprocess.check_output([exe, "-version"], text=True, timeout=30).strip()
    config = {
        "version": version,
        "period_ns": period,
        "steps_per_cell": steps,
        "jobs": jobs,
        "threads": 1,
        "methods": methods,
        "seeds": seeds,
        "platform": {f: digest(platform / f) for f in PLATFORM},
        "flow": digest(SCRIPT),
        "designs": {},
        "machine": machine(),
    }
    model = None
    if any(m.startswith("gasa") for m in methods):
        if not checkpoint.is_file():
            raise ValueError(
                "Supply the v0.6.3 GraphSAGE model or select classical --methods"
            )
        from .quality import load_quality

        model = load_quality(checkpoint)
        config["model"] = digest(checkpoint)
    circuits = {}
    for name, path in designs:
        if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", name) or name in circuits:
            raise ValueError("Use unique simple top module names")
        c, report = parse_yosys(path, platform / PLATFORM[1], name)
        module = json.loads(path.read_text())["modules"][name]
        verilog(module, c)
        circuits[name] = (module, c)
        config["designs"][name] = report["netlist_sha256"]
    if not circuits:
        raise ValueError("No designs selected")
    output.mkdir(parents=True, exist_ok=False)
    (output / "settings.json").write_text(json.dumps(config, indent=2) + "\n")
    tasks = []
    rows = []
    with ThreadPoolExecutor(jobs) as pool:
        for seed in seeds:
            for name, (module, c) in circuits.items():
                reference = Grid(place(c, seed)).metrics()
                for method in methods:
                    folder = output / f"{name}-{seed}-{method}"
                    folder.mkdir()
                    placed = placement(c, seed, method, model, steps)
                    placed.save(folder / "placement.json")
                    emit(folder, module, placed, period)
                    values = Grid(placed).metrics()
                    row = {
                        "design": name,
                        "seed": seed,
                        "method": method,
                        "cells": len(c.macros),
                        "hpwl_um": values.hpwl / 1000,
                        "score": score(values, reference),
                        "folder": folder.name,
                    }
                    tasks.append((row, pool.submit(route, exe, platform, folder)))
        for row, task in tasks:
            try:
                row.update(task.result())
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                row["error"] = str(exc)
            print(row["folder"], row.get("error", row.get("wire_um")), flush=True)
            rows.append(row)
            (output / row["folder"] / "metrics.json").write_text(
                json.dumps(row, indent=2) + "\n"
            )
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    if any("error" in row for row in rows):
        raise ValueError(
            "OpenROAD failures recorded in results.csv. See the individual openroad.log files."
        )
    (output / "summary.json").write_text(
        json.dumps({"settings": config, "rows": rows}, indent=2) + "\n"
    )


def routing_view(path: Path):
    """Read center-line segments in the DEF dialect written by this flow."""
    text = path.read_text()
    die = re.search(r"DIEAREA\s+\( 0 0 \) \( (\d+) (\d+) \)", text)
    units = re.search(r"UNITS DISTANCE MICRONS (\d+)", text)
    if not die or not units:
        raise ValueError("Missing DEF geometry")
    segments = {}
    clocks = {}
    # Match actual routed pins (including inserted buffers). A reported net
    # may fan out, so show its complete tree, not an inferred branch.
    paths = {"setup": {}, "hold": {}}
    pins = {}
    for kind in paths:
        report = path.with_name(kind + ".rpt")
        if not report.is_file() or report.is_symlink():
            continue
        arrival = report.read_text().partition("data arrival time")[0]
        pins[kind] = set(re.findall(r"[\^v] (\w+)/(\w+) ", arrival))
        pins[kind].update(
            ("PIN", p) for p in re.findall(r"[\^v] (p\d+) \((?:in|out)\)", arrival)
        )
    selected = set()
    clock = False
    section = text.split("\nNETS ", 1)[1].split("END NETS", 1)[0]
    line_pattern = re.compile(
        r"(?:ROUTED|NEW) metal(\d+)(?: TAPER)? \( (\d+) (\d+)(?: \d+)? \) \( ([\d*]+) ([\d*]+)(?: \d+)? \)"
    )
    for line in section.splitlines():
        if line.lstrip().startswith("- "):
            clock = False
            selected.clear()
        if "(" in line and "ROUTED" not in line and "NEW" not in line:
            endpoints = set(re.findall(r"\( (\w+) (\w+) \)", line))
            selected.update(k for k, reported in pins.items() if reported & endpoints)
        if "+ USE CLOCK" in line:
            clock = True
        match = line_pattern.search(line)
        if match:
            layer, x, y, a, b = match.groups()
            dest = clocks if clock else segments
            dest.setdefault(layer, []).append(
                [int(x), int(y), int(x if a == "*" else a), int(y if b == "*" else b)]
            )
            if not clock:
                for k in selected:
                    paths[k].setdefault(layer, []).append(dest[layer][-1])
    if not segments:
        raise ValueError("No routing segments")
    return {
        "width": int(die[1]),
        "height": int(die[2]),
        "units": int(units[1]),
        **paths,
        "signal": segments,
        "clock": clocks,
    }


def global_metrics(folder):
    """Read global routing estimates, never report these as detailed DRC or SPEF."""
    log = (folder / "openroad.log").read_text()
    if "SM_COMPLETE" not in log or "[ERROR" in log:
        raise ValueError("Incomplete global route")

    def last(pattern):
        values = re.findall(pattern, log, re.MULTILINE)
        if not values:
            raise ValueError(f"Missing global metric {pattern}")
        return float(values[-1])

    length = sum(
        float(l)
        for l in re.findall(r"^metal\d+\s+([.\d]+)um\s+\d+%", log, re.MULTILINE)
    )
    if not length:
        raise ValueError("No global wiring")
    result = {
        "wire_um": round(length, 2),
        "overflow": int(last(r"^Total\s+\d+\s+\d+\s+[.\d]+%\s+\d+ /\s*\d+ /\s*(\d+)")),
    }
    for name, tag in (("setup", "max"), ("hold", "min")):
        if "Startpoint:" not in (folder / (name + ".rpt")).read_text():
            raise ValueError("Missing path")
        result[name + "_ns"] = last(rf"^worst slack {tag} ([-.\d]+)$")
        result[name + "_tns_ns"] = last(rf"^tns {tag} ([-.\d]+)$")
    return result
