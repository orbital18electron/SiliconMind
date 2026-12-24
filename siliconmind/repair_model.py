"""Joint supervision from post-repair paths and signed changes in slack."""

import torch
from torch import nn

from .directed_sage import Directed, encode, topology
from .hybrid import KINDS, deltas
from .model import Circuit
from .timing import critical_cells


class RepairSAGE(Directed):
    def __init__(self):
        super().__init__(directed=False)
        self.path = nn.Linear(32, 2)
        self.slack = nn.Linear(64, 2)
        self.register_buffer("center", torch.zeros(2))
        self.register_buffer("scale", torch.ones(2))

    def forward(self, x, edges, sizes):
        paths, changes = super().forward(x, edges, sizes)
        return paths.reshape(-1, 2), changes.reshape(-1, 2)


def train(root, rows, lib):
    graphs, edges, targets, sizes = [], [], [], []
    for r in rows:
        d = root / r["folder"]
        c = Circuit.load(d / "placement.json")
        x, e = encode(c, topology((d / "chip.v").read_text(), c, lib))
        graphs.append(x)
        edges.append(e + len(targets))
        sizes.append(len(x))
        targets.extend(
            zip(
                *(
                    critical_cells((d / (k + ".rpt")).read_text(), len(x))
                    for k in KINDS
                ),
                strict=True,
            )
        )
    torch.manual_seed(93)
    model = RepairSAGE()
    opt = torch.optim.Adam(model.parameters(), lr=0.007)
    x = torch.cat(graphs)
    edge = torch.cat(edges, dim=1)
    y = torch.tensor(targets, dtype=torch.float32)
    weight = (1 - y.mean(0)) / y.mean(0)
    z = torch.tensor([deltas(r) for r in rows])
    model.center.copy_(z.mean(0))
    model.scale.copy_(z.std(0, unbiased=False).clamp_min(0.001))
    z = (z - model.center) / model.scale
    for _ in range(50):
        logits, pred = model(x, edge, sizes)
        loss = nn.functional.binary_cross_entropy_with_logits(
            logits, y, pos_weight=weight
        ) + nn.functional.mse_loss(pred, z)
        opt.zero_grad()
        loss.backward()
        opt.step()
    return model.eval()


@torch.inference_mode()
def infer(model, c, topo):
    logits, z = model(*encode(c, topo), [len(c.macros)])
    delta = z[0] * model.scale + model.center
    # Less expected recovery increases setup urgency or hold protection.
    urgency = torch.sigmoid(-z[0])
    setup, hold = logits.sigmoid().unbind(1)
    return ((0.5 + urgency[0]) * setup - urgency[1] * hold).tolist(), delta.tolist()
