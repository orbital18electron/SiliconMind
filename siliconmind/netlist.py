"""Convert mapped Yosys JSON and LEF cell sizes to the placement model."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from math import ceil, sqrt
from pathlib import Path

from .model import Circuit, Macro, Net, Pin

UNITS = 1000


class NetlistError(ValueError):
    """Input violates the supported netlist schema."""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_sizes(path: Path) -> dict[str, tuple[int, int]]:
    """Read the MACRO / SIZE subset of LEF in thousandths of a micron."""
    sizes = {}
    name = None
    size = None
    for line_no, raw in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        line = raw.partition("#")[0].strip()
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0] == "MACRO":
            if name is not None or len(tokens) != 2 or tokens[1] in sizes:
                raise ValueError(f"Invalid or duplicate MACRO at line {line_no}")
            name = tokens[1]
            size = None
        elif name and tokens[0] == "SIZE":
            match = re.fullmatch(r"SIZE\s+(\S+)\s+BY\s+([^\s;]+)\s*;", line)
            if not match or size is not None:
                raise ValueError(f"Invalid SIZE for {name} at line {line_no}")
            try:
                w, h = (Decimal(s) * UNITS for s in match.groups())
            except InvalidOperation as e:
                raise ValueError(f"Invalid dimensions for {name}") from e
            if any(
                not v.is_finite() or v <= 0 or v != v.to_integral_value()
                for v in (w, h)
            ):
                raise ValueError(f"Expected positive whole nanometres for {name}")
            size = (int(w), int(h))
        elif name and tokens == ["END", name]:
            if size is None:
                raise ValueError(f"No SIZE for {name}")
            sizes[name] = size
            name = None
    if name or not sizes:
        raise ValueError("Incomplete or empty LEF macro library")
    return sizes


def _mapping(value: object, what: str) -> dict:
    if not isinstance(value, dict):
        raise NetlistError(f"Expected object for {what}")
    return value


def parse_yosys(
    source: Path, lef: Path, top: str, utilization: float = 0.22
) -> tuple[Circuit, dict]:
    if not 0 < utilization <= 1:
        raise ValueError("Utilization must be in (0, 1]")
    sizes = read_sizes(lef)
    data = _mapping(json.loads(source.read_text(encoding="utf8")), "Yosys JSON")
    modules = _mapping(data.get("modules"), "modules")
    if top not in modules:
        raise ValueError(f"Unknown top module {top}")
    module = _mapping(modules[top], top)
    cells = _mapping(module.get("cells"), "cells")
    ports = _mapping(module.get("ports", {}), "ports")
    macros = {}
    types = {}
    users: dict[int, dict[str, None]] = defaultdict(dict)
    constants = duplicates = scope = 0
    for name, record in sorted(cells.items()):
        cell = _mapping(record, name)
        kind = cell.get("type")
        if kind == "$scopeinfo":
            scope += 1
            continue
        if not isinstance(kind, str) or kind not in sizes:
            raise ValueError(
                f"{name}: missing LEF size for {kind}. Flatten and map the design first."
            )
        if kind in modules and _mapping(modules[kind], kind).get("cells"):
            raise ValueError(f"Unflattened module {kind}")
        types[name] = kind
        macros[name] = Macro(name, *sizes[kind])
        for port, bits in _mapping(
            cell.get("connections"), name + ".connections"
        ).items():
            if not isinstance(bits, list):
                raise NetlistError(f"Expected bit array for {name}.{port}")
            for bit in bits:
                if bit in ("0", "1", "x", "z"):
                    constants += 1
                elif type(bit) is int and bit >= 0:
                    duplicates += name in users[bit]
                    users[bit][name] = None
                else:
                    raise ValueError(f"Invalid bit on {name}.{port}: {bit}")
    if not macros:
        raise ValueError("No mapped cells")
    nets = []
    ids = []
    for bit, members in sorted(users.items()):
        if len(members) < 2:
            continue
        ids.append(bit)
        nets.append(
            Net(
                tuple(
                    Pin(n, macros[n].width // 2, macros[n].height // 2) for n in members
                )
            )
        )
    if not nets:
        raise ValueError("No signal bits connect two distinct cells")
    area = sum(m.width * m.height for m in macros.values())
    side = max(
        ceil(sqrt(area / utilization)),
        max(max(m.width, m.height) for m in macros.values()),
    )
    circuit = Circuit(side, side, tuple(macros.values()), tuple(nets))
    report = {
        "format": "yosys-lef",
        "top": top,
        "creator": data.get("creator"),
        "netlist_sha256": digest(source),
        "lef_sha256": digest(lef),
        "units_per_micron": UNITS,
        "pin_model": "integer cell centers",
        "target_utilization": utilization,
        "actual_utilization": area / side**2,
        "cell_types": types,
        "type_counts": dict(Counter(types.values())),
        "signal_bit_ids": ids,
        "excluded_top_ports": len(ports),
        "constant_connections": constants,
        "collapsed_cell_bit_repeats": duplicates,
        "single_cell_bits": len(users) - len(ids),
        "scope_records": scope,
    }
    return circuit, report


def convert(
    source: Path, lef: Path, top: str, output: Path, utilization: float = 0.22
) -> None:
    c, report = parse_yosys(source, lef, top, utilization)
    output.mkdir(parents=True, exist_ok=False)
    c.save(output / "circuit.json")
    report["circuit_sha256"] = digest(output / "circuit.json")
    (output / "import.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(
        f"{top}: {len(c.macros)} cells, {len(c.nets)} multi-cell bits, {c.width} × {c.height} nm"
    )
