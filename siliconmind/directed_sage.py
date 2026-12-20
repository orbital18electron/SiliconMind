"""Nangate45 timing features and separate incoming/outgoing GraphSAGE channels."""

import math
import re
from collections import defaultdict
from statistics import mean

import torch
from torch import nn

from .model import Circuit
from .sage import neighbor_mean
from .timing import critical_cells


def blocks(text, kind):
    # The pinned Nangate library uses unquoted cell and pin names.
    matches = list(re.finditer(r"(?m)^\s*" + kind + r"\s*\(\s*(\w+)\s*\)\s*\{", text))
    for i, m in enumerate(matches):
        yield (
            m[1],
            text[m.end() : matches[i + 1].start() if i + 1 < len(matches) else None],
        )


def library(path):
    text = path.read_text()
    if not re.search(r'time_unit\s*:\s*"1ns"', text) or not re.search(
        r"capacitive_load_unit\s*\(1,ff\)", text
    ):
        raise ValueError("Expected ns and fF library")
    cells = {}
    for name, body in blocks(text, "cell"):
        pins = {}
        for pin, record in blocks(body, "pin"):
            direction = re.search(r"\bdirection\s*:\s*(input|output)\s*;", record)
            if not direction:
                continue
            attr = "capacitance" if direction[1] == "input" else "max_capacitance"
            cap = re.search(r"\b" + attr + r"\s*:\s*([\deE.+-]+)", record)
            delays = []
            for values in re.findall(
                r"cell_(?:rise|fall)\s*\([^)]*\)\s*\{[^}]*?values\s*\((.*?)\);",
                record,
                re.DOTALL,
            ):
                table = [
                    float(v)
                    for v in re.findall(r"[-+]?(?:\d*\.)?\d+(?:[eE][-+]?\d+)?", values)
                ]
                if table:
                    delays.append(table[len(table) // 2])
            pins[pin] = (direction[1], float(cap[1]) if cap else 0, mean(delays or [0]))
        cells[name] = pins
    return cells


def topology(source, c, lib):
    """Read only SiliconMind's scalar exporter. Never infer direction from pin order."""
    drivers = {}
    sinks = defaultdict(list)
    features = []
    for kind, index, args in re.findall(r"(?m)^(\w+) u(\d+) \((.*)\);$", source):
        i = int(index)
        if i != len(features) or kind not in lib:
            raise ValueError("Unknown mapped cell")
        cap = drive = delay = 0
        for pin, wire in re.findall(r"\.(\w+)\(([pn]\d+)\)", args):
            if pin not in lib[kind]:
                raise ValueError(f"Missing Liberty pin {kind}/{pin}")
            direction, value, t = lib[kind][pin]
            if direction == "input":
                cap += value
                if pin != "CK":
                    sinks[wire].append((i, value))
            else:
                if wire in drivers:
                    raise ValueError("Multiple drivers")
                drivers[wire] = i
                drive += value
                delay = max(delay, t)
        features.append(
            [
                float(kind.startswith("DFF")),
                math.log1p(cap),
                math.log1p(drive),
                delay * 10,
                0.0,
                0.0,
            ]
        )
    if len(features) != len(c.macros):
        raise ValueError("Cell alias mismatch")
    edges = []
    for wire, loads in sinks.items():
        if wire not in drivers:
            if not wire.startswith("p"):
                raise ValueError("Undriven internal signal")
            continue
        src = drivers[wire]
        features[src][4] += sum(v for _, v in loads)
        features[src][5] += len(loads)
        edges.extend((src, dst) for dst, _ in loads)
    if not edges:
        raise ValueError("Empty signal graph")
    for row in features:
        row[4:] = [math.log1p(v) for v in row[4:]]
    return torch.tensor(features), torch.tensor(edges).T.contiguous()


def encode(c, topo):
    x, edges = topo
    geo = torch.tensor(
        [
            [
                (m.origin[0] + m.width / 2) / c.width,
                (m.origin[1] + m.height / 2) / c.height,
                m.width / 1000,
                m.height / 1000,
            ]
            for m in c.macros
        ]
    )
    return torch.cat((geo, x), dim=1), edges


class Directed(nn.Module):
    def __init__(self, directed=True):
        super().__init__()
        self.directed = directed
        self.layers = nn.ModuleList([nn.Linear(30, 32), nn.Linear(96, 32)])
        self.path = nn.Linear(32, 1)
        self.slack = nn.Linear(64, 1)

    def forward(self, x, edges, sizes):
        reverse = edges.flip(0)
        if not self.directed:
            edges = torch.cat([edges, reverse], dim=1)
            reverse = edges
        for layer in self.layers:
            x = layer(
                torch.cat(
                    [x, neighbor_mean(x, edges), neighbor_mean(x, reverse)], dim=1
                )
            ).relu()
        pooled = torch.stack(
            [torch.cat([g.mean(0), g.amax(0)]) for g in x.split(sizes)]
        )
        return self.path(x).flatten(), self.slack(pooled).flatten()


def train(root, rows, lib, directed):
    graphs = []
    target = []
    slack = []
    sizes = []
    offsets = []
    for row in rows:
        d = root / row["folder"]
        c = Circuit.load(d / "placement.json")
        x, e = encode(c, topology((d / "chip.v").read_text(), c, lib))
        offsets.append(e + len(target))
        graphs.append(x)
        sizes.append(len(x))
        target.extend(critical_cells((d / "setup.rpt").read_text(), len(x)))
        slack.append(row["setup_ns"])
    torch.manual_seed(91)
    model = Directed(directed)
    opt = torch.optim.Adam(model.parameters(), lr=0.007)
    x = torch.cat(graphs)
    edges = torch.cat(offsets, dim=1)
    y = torch.tensor(target, dtype=torch.float32)
    z = torch.tensor(slack)
    scale = (1 - y.mean()) / y.mean()
    for _ in range(50):
        logits, pred = model(x, edges, sizes)
        loss = nn.functional.binary_cross_entropy_with_logits(
            logits, y, pos_weight=scale
        ) + nn.functional.mse_loss(pred, z)
        opt.zero_grad()
        loss.backward()
        opt.step()
    return model.eval()


@torch.inference_mode()
def infer(model, c, topo):
    logits, slack = model(*encode(c, topo), [len(c.macros)])
    values = dict(
        zip((m.name for m in c.macros), logits.sigmoid().tolist(), strict=True)
    )
    return [mean(values[p.macro] for p in n.pins) for n in c.nets], slack.item()
