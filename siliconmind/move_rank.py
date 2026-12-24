"""Pairwise GraphSAGE ranking from measured, matched post-repair placements."""

import json
from itertools import combinations
from statistics import fmean

import torch
from torch import nn

from .alternatives import candidates
from .classical import _cost
from .directed_sage import encode, topology
from .model import Circuit
from .netlist import digest
from .sage import SageLayer

VALIDATION = {"timer", "mac8"}


def outcome(r):
    """Prioritize routability, hold feasibility, then worst setup slack."""
    return -r["overflow"], min(0.0, r["hold_ns"]), r["setup_ns"]


def features(c, src, moves, nets, layout, *, weighted=False):
    """Live geometry and mean incident span, using the original pins."""
    norm = sum(n.weight for n in nets) if weighted else len(nets)
    try:
        rows = []
        for m in moves:
            layout[src.name] = m
            span = (
                sum(_cost(n, layout) for n in nets)
                if weighted
                else sum(_cost(n, layout) / n.weight for n in nets)
            )
            x = (m.x + m.width / 2) / c.width
            y = (m.y + m.height / 2) / c.height
            rows.append(
                (
                    x,
                    y,
                    abs(x - 0.5),
                    abs(y - 0.5),
                    abs(m.x - src.x) / c.width,
                    abs(m.y - src.y) / c.height,
                    span / ((norm or 1) * (c.width + c.height)),
                )
            )
    finally:
        layout[src.name] = src
    return rows


class MoveRank(nn.Module):
    """Encode the graph once, then score destinations by cell-specific coefficients."""

    def __init__(self):
        super().__init__()
        self.first = SageLayer(10, 16)
        self.second = SageLayer(16, 16)
        self.head = nn.Linear(16, 7)

    def forward(self, x, edges):
        edges = torch.cat((edges, edges.flip(0)), 1)
        return self.head(self.second(self.first(x, edges), edges))


@torch.inference_mode()
def predictor(model, c, topo):
    coeff = dict(
        zip((m.name for m in c.macros), model(*encode(c, topo)).tolist(), strict=True)
    )

    def rank(src, moves, nets, layout):
        rows = features(c, src, moves, nets, layout)
        weights = coeff[src.name]
        scores = [sum(a * b for a, b in zip(row, weights, strict=True)) for row in rows]
        return moves[max(range(len(moves)), key=scores.__getitem__)]

    return rank


def comparisons(groups):
    pairs = []
    for g, group in enumerate(groups):
        for i, j in combinations(range(3), 2):
            a, b = outcome(group[i]), outcome(group[j])
            if a != b:
                pairs.append((g, i, j) if a > b else (g, j, i))
    if not pairs:
        raise ValueError("No non-tied timing outcomes")
    return torch.tensor(pairs).T


def summarize(groups, scores):
    g, win, lose = comparisons(groups)
    diff = scores[g, win] - scores[g, lose]
    picks = scores.argmax(1).tolist()
    best = [max(group, key=outcome) for group in groups]
    chosen = [group[i] for group, i in zip(groups, picks, strict=True)]
    return {
        "pairs": len(g),
        "accuracy": float(((diff > 0).float() + 0.5 * (diff == 0)).mean()),
        "top": sum(outcome(a) == outcome(b) for a, b in zip(best, chosen, strict=True)),
        "setup_gap_ps": 1000
        * fmean(
            a["setup_ns"] - b["setup_ns"] for a, b in zip(best, chosen, strict=True)
        ),
    }


def train(root, source, lib, config, *, with_residual=False):
    data = json.loads((root / "summary.json").read_text())
    cfg = data["settings"]
    if cfg["source"] != config["training"] or any(
        cfg[k] != config[k]
        for k in ("flow", "closure", "version", "platform", "setup_margin_ns")
    ):
        raise ValueError(
            "Move labels require the same source, platform and repair flow"
        )
    starts = json.loads((source / "summary.json").read_text())["rows"]
    rows = data["rows"]
    if len(rows) != len(starts) * 3:
        raise ValueError("Expected three alternatives per placement")
    graphs, edges, indices, inputs, groups, held = [], [], [], [], [], []
    offset = 0
    for j, start in enumerate(starts):
        d = source / start["folder"]
        if d.resolve().parent != source.resolve():
            raise ValueError("Invalid start")
        c = Circuit.load(d / "placement.json")
        group = rows[3 * j : 3 * j + 3]
        i, moves = candidates(c, (d / "setup.rpt").read_text(), 94000 + j)
        for r, m in zip(group, moves, strict=True):
            if (r["start"], r["design"], r["seed"], r["cell"], r["x"], r["y"]) != (
                d.name,
                start["design"],
                94000 + j,
                i,
                m.x,
                m.y,
            ) or "error" in r:
                raise ValueError("Unmatched move labels")
        src = c.macros[i]
        nets = [
            n
            for n in c.nets
            if len(n.pins) <= 64 and any(p.macro == src.name for p in n.pins)
        ]
        inputs.append(features(c, src, moves, nets, {m.name: m for m in c.macros}))
        x, e = encode(c, topology((d / "chip.v").read_text(), c, lib))
        indices.append(i + offset)
        graphs.append(x)
        edges.append(e + offset)
        offset += len(x)
        groups.append(group)
        held.append(start["design"] in VALIDATION)
    x = torch.cat(graphs)
    edge = torch.cat(edges, 1)
    inp = torch.tensor(inputs)
    mask = torch.tensor(held)
    fit = [v for v, h in zip(groups, held, strict=True) if not h]
    test = [v for v, h in zip(groups, held, strict=True) if h]
    g, w, l = comparisons(fit)
    torch.manual_seed(94)
    model = MoveRank()
    opt = torch.optim.Adam(model.parameters(), lr=0.006, weight_decay=0.001)

    def score():
        return (model(x, edge)[indices, None, :] * inp).sum(-1)

    for _ in range(50):
        values = score()[~mask]
        loss = nn.functional.softplus(values[g, l] - values[g, w]).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
    model.eval()
    with torch.no_grad():
        stats = {
            "seed": 94,
            "labels": digest(root / "summary.json"),
            "train_groups": len(fit),
            "train_pairs": len(g),
            "validation_designs": sorted(VALIDATION),
            "validation_groups": len(test),
            "sage": summarize(test, score()[mask]),
            "hpwl": summarize(test, -inp[mask, :, -1]),
        }
    if with_residual:
        from . import residual

        correction, stats["residual"] = residual.train(
            x, edge, indices, inp, mask, fit, test
        )
        return model, stats, correction
    return model, stats
