"""Load-weighted GraphSAGE for the scalar Nangate45 exporter."""

import math
import re
from bisect import bisect_right
from collections import defaultdict
from statistics import mean

import torch
from torch import nn

from .directed_sage import blocks, encode, topology
from .model import Circuit
from .timing import critical_cells


def interpolate(xs, ys, z, x, y):
    """Bilinear interpolation with saturation at the characterized load/slew bounds."""

    def interval(axis, v):
        lo = max(0, min(len(axis) - 2, bisect_right(axis, v) - 1))
        return lo, min(1, max(0, (v - axis[lo]) / (axis[lo + 1] - axis[lo])))

    i, a = interval(xs, x)
    j, b = interval(ys, y)
    return sum(
        f * g * z[(i + di) * len(ys) + j + dj]
        for di, f in enumerate((1 - a, a))
        for dj, g in enumerate((1 - b, b))
    )


def tables(path):
    """Index cell rise/fall tables by (cell, related input, output)."""
    result = defaultdict(list)

    def numbers(s):
        return tuple(map(float, re.findall(r"[-+]?(?:\d*\.)?\d+(?:[eE][-+]?\d+)?", s)))

    for cell, body in blocks(path.read_text(), "cell"):
        for out, record in blocks(body, "pin"):
            for arc in re.split(r"\btiming\s*\(\s*\)", record)[1:]:
                related = re.search(r'\brelated_pin\s*:\s*"(\w+)"', arc)
                if not related:
                    continue
                for table in re.findall(
                    r"cell_(?:rise|fall)\s*\(Timing_7_7\)\s*\{([^}]+)\}", arc
                ):
                    entries = []
                    for field in ("index_1", "index_2", "values"):
                        match = re.search(field + r"\s*\((.*?)\)\s*;", table, re.DOTALL)
                        if not match:
                            raise ValueError(f"Missing {field} for {cell}/{out}")
                        entries.append(numbers(match[1]))
                    x, y, z = entries
                    if (
                        min(len(x), len(y)) < 2
                        or len(z) != len(x) * len(y)
                        or any(sorted(set(axis)) != list(axis) for axis in [x, y])
                    ):
                        raise ValueError("Bad Liberty delay table")
                    result[cell, related[1], out].append((x, y, z))
    if not result:
        raise ValueError("Missing timing arcs")
    return result


def graph(c, source, ports, lib, arcs):
    """Add fixed ports and one signal edge per receiving pin. Omit clock edges."""
    base, _ = topology(source, c, lib)
    nodes = []
    names = []
    drivers = {}
    sinks = defaultdict(list)
    outputs = defaultdict(list)
    inst = []
    coords = {
        p: (float(x), float(y))
        for p, x, y in re.findall(
            r"place_pin -pin_name (p\d+).*?-location \{([.\d]+) ([.\d]+)\}", ports
        )
    }
    for direction, p in re.findall(r"^(input|output) (p\d+);", source, re.MULTILINE):
        i = len(c.macros) + len(nodes)
        if p not in coords:
            raise ValueError(f"Missing port location for {p}")
        x, y = coords[p]
        inp = direction == "input"
        nodes.append(
            [
                (1000 * x - 1900) / c.width,
                (1000 * y - 2800) / c.height,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                float(inp),
                float(not inp),
            ]
        )
        names.append(p)
        if inp:
            drivers[p] = i
        else:
            sinks[p].append((i, "", 5.0))
    for kind, idx, args in re.findall(r"(?m)^(\w+) u(\d+) \((.*)\);$", source):
        i = int(idx)
        inst.append(kind)
        for pin, w in re.findall(r"\.(\w+)\(([pn]\d+)\)", args):
            direction, cap, _ = lib[kind][pin]
            if direction == "output":
                outputs[i].append((pin, w))
                drivers[w] = i
            elif pin != "CK":
                sinks[w].append((i, pin, cap))
    loads = {w: sum(t[2] for t in pins) for w, pins in sinks.items()}
    edges = []
    weights = []
    for w, pins in sinks.items():
        if w not in drivers:
            raise ValueError(f"Missing driver for {w}")
        src = drivers[w]
        if src >= len(inst):
            nodes[src - len(inst)][8:10] = [math.log1p(loads[w]), math.log1p(len(pins))]
        for dst, pin, cap in pins:
            # Worst characterized transition through this input, at 50 ps slew.
            delay = max(
                (
                    interpolate(*tab, 0.05, loads.get(wire, 0))
                    for out, wire in outputs[dst]
                    for tab in arcs.get((inst[dst], pin, out), ())
                ),
                default=0.0,
            )
            edges.append((src, dst))
            weights.append([cap, delay])
    return (
        base,
        torch.tensor(nodes),
        torch.tensor(edges).T.contiguous(),
        torch.tensor(weights),
        names,
    )


def encode_graph(c, g):
    base, ports, edges, weights, _ = g
    x, _ = encode(c, (base, edges))
    return (
        torch.cat((torch.cat((x, x.new_zeros((len(x), 2))), dim=1), ports)),
        edges,
        weights,
    )


def aggregate(x, src, dst, weights):
    """Capacitance-weighted messages with load and delay retained as edge features."""
    cap = weights[:, 0:1].clamp_min(0.001)
    msg = torch.cat([x[src], torch.log1p(cap), weights[:, 1:] * 10], dim=1)
    total = x.new_zeros((len(x), msg.size(1))).index_add_(0, dst, cap * msg)
    norm = x.new_zeros((len(x), 1)).index_add_(0, dst, cap)
    return total / norm.clamp_min(0.001)


class Electrical(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.ModuleList([nn.Linear(40, 32), nn.Linear(100, 32)])
        self.path = nn.Linear(32, 1)
        self.slack = nn.Linear(64, 1)

    def forward(self, x, edges, weights, sizes):
        src, dst = edges
        for layer in self.layers:
            x = layer(
                torch.cat(
                    (
                        x,
                        aggregate(x, src, dst, weights),
                        aggregate(x, dst, src, weights),
                    ),
                    dim=1,
                )
            ).relu()
        pooled = torch.stack(
            [torch.cat([g.mean(0), g.amax(0)]) for g in x.split(sizes)]
        )
        return self.path(x).flatten(), self.slack(pooled).flatten()


def train(root, rows, lib, arcs):
    features, edges, weights, targets, sizes = [], [], [], [], []
    for r in rows:
        folder = root / r["folder"]
        c = Circuit.load(folder / "placement.json")
        g = graph(
            c,
            (folder / "chip.v").read_text(),
            (folder / "pins.tcl").read_text(),
            lib,
            arcs,
        )
        x, e, w = encode_graph(c, g)
        features.append(x)
        edges.append(e + len(targets))
        weights.append(w)
        sizes.append(len(x))
        report = (folder / "setup.rpt").read_text()
        targets.extend(critical_cells(report, len(c.macros)))
        endpoints = set(
            re.findall(r"^(?:Startpoint|Endpoint): (p\d+)\b", report, re.MULTILINE)
        )
        targets.extend(int(name in endpoints) for name in g[-1])
    torch.manual_seed(91)
    model = Electrical()
    opt = torch.optim.Adam(model.parameters(), lr=0.007)
    inputs = (torch.cat(features), torch.cat(edges, 1), torch.cat(weights), sizes)
    y = torch.tensor(targets, dtype=torch.float32)
    z = torch.tensor([r["setup_ns"] for r in rows])
    for _ in range(50):
        logits, slack = model(*inputs)
        loss = nn.functional.binary_cross_entropy_with_logits(
            logits, y, pos_weight=(1 - y.mean()) / y.mean()
        ) + nn.functional.mse_loss(slack, z)
        opt.zero_grad()
        loss.backward()
        opt.step()
    return model.eval()


@torch.inference_mode()
def infer(model, c, g):
    x, e, w = encode_graph(c, g)
    logits, slack = model(x, e, w, [len(x)])
    prob = logits.sigmoid().tolist()
    values = {m.name: prob[i] for i, m in enumerate(c.macros)}
    return [mean(values[p.macro] for p in n.pins) for n in c.nets], slack.item()
