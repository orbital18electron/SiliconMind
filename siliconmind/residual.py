"""A bounded correction to the wirelength rule, trained on repaired timing pairs."""

from math import tanh

import torch
from torch import nn

from .directed_sage import encode
from .move_rank import MoveRank, comparisons, features, outcome, summarize

CAP = 0.04
TEMPERATURE = 0.05


class Residual(MoveRank):
    def __init__(self):
        super().__init__()
        self.head = nn.Linear(16, 6)
        # Start from the exact HPWL choice. The network only sees geometry
        # in the correction term and cannot directly cancel the HPWL coefficient.
        nn.init.zeros_(self.head.weight)
        nn.init.zeros_(self.head.bias)


def scores(coeff, rows):
    adjustment = (coeff[:, None, :] * rows[:, :, :6]).sum(-1)
    return -rows[:, :, 6] + CAP * adjustment.tanh()


def train(x, edge, indices, inp, mask, fit, test):
    torch.manual_seed(95)
    model = Residual()
    opt = torch.optim.Adam(model.parameters(), lr=0.006, weight_decay=0.001)
    g, w, l = comparisons(fit)
    for _ in range(50):
        values = scores(model(x, edge)[indices], inp)[~mask]
        loss = nn.functional.softplus(
            (values[g, l] - values[g, w]) / TEMPERATURE
        ).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
    model.eval()
    with torch.no_grad():
        values = scores(model(x, edge)[indices], inp)[mask]
        result = summarize(test, values)
        changes = [
            (outcome(group[a]), outcome(group[b]))
            for group, a, b in zip(
                test,
                values.argmax(1).tolist(),
                inp[mask, :, 6].argmin(1).tolist(),
                strict=True,
            )
            if a != b
        ]
        result.update(
            seed=95,
            cap=CAP,
            temperature=TEMPERATURE,
            overrides=len(changes),
            improved=sum(a > b for a, b in changes),
            worsened=sum(a < b for a, b in changes),
        )
    return model, result


class Predictor:
    def __init__(self, model, c, topo):
        self.model = model
        self.topo = topo
        self.overrides = 0
        self.refresh(c)

    @torch.inference_mode()
    def refresh(self, c):
        self.c = c
        self.coeff = dict(
            zip(
                (m.name for m in c.macros),
                self.model(*encode(c, self.topo)).tolist(),
                strict=True,
            )
        )

    def __call__(self, src, moves, nets, layout):
        rows = features(self.c, src, moves, nets, layout, weighted=True)
        weights = self.coeff[src.name]
        base = min(range(len(rows)), key=lambda i: rows[i][-1])
        values = [
            -r[-1] + CAP * tanh(sum(a * b for a, b in zip(weights, r[:6], strict=True)))
            for r in rows
        ]
        pick = max(range(len(rows)), key=values.__getitem__)
        self.overrides += int(pick != base)
        return moves[pick]
