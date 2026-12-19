"""Full-neighborhood mean GraphSAGE on cell–net incidence graphs."""

import math
from typing import NamedTuple

import torch
from torch import Tensor, nn

from .model import Circuit

FEATURES = (
    "is_cell",
    "center_x",
    "center_y",
    "width",
    "height",
    "log_degree",
    "log_weight",
)
HIDDEN = 32


class Graph(NamedTuple):
    x: Tensor
    edges: Tensor
    cells: Tensor


def graph(c: Circuit) -> Graph:
    """Only the initial placement is visible to the encoder."""
    n = len(c.macros)
    index = {m.name: i for i, m in enumerate(c.macros)}
    degrees = [0] * n
    src = []
    dst = []
    net_features = []
    for j, net in enumerate(c.nets, n):
        members = sorted({index[p.macro] for p in net.pins})
        for i in members:
            src.extend((i, j))
            dst.extend((j, i))
            degrees[i] += 1
        net_features.append(
            [0, 0, 0, 0, 0, math.log1p(len(members)), math.log1p(net.weight)]
        )
    features = []
    for m, d in zip(c.macros, degrees, strict=True):
        x, y = m.origin
        features.append(
            [
                1,
                (x + m.width / 2) / c.width - 0.5,
                (y + m.height / 2) / c.height - 0.5,
                m.width / c.width,
                m.height / c.height,
                math.log1p(d),
                0,
            ]
        )
    return Graph(
        torch.tensor(features + net_features, dtype=torch.float32),
        torch.tensor([src, dst], dtype=torch.long),
        torch.arange(n),
    )


def batch(graphs: list[Graph]) -> Graph:
    """Disjoint union. Offsets ensure messages stay within a circuit."""
    edges = []
    cells = []
    offset = 0
    for g in graphs:
        edges.append(g.edges + offset)
        cells.append(g.cells + offset)
        offset += len(g.x)
    return Graph(
        torch.cat([g.x for g in graphs]), torch.cat(edges, dim=1), torch.cat(cells)
    )


def neighbor_mean(x: Tensor, edges: Tensor) -> Tensor:
    src, dst = edges
    sums = torch.zeros_like(x).index_add_(0, dst, x.index_select(0, src))
    counts = torch.bincount(dst, minlength=len(x)).clamp_min(1)
    return sums / counts[:, None]


class SageLayer(nn.Module):
    """Concatenate a node's own features with the mean of its neighbors."""

    def __init__(self, inputs: int, outputs: int):
        super().__init__()
        self.linear = nn.Linear(inputs * 2, outputs)

    def forward(self, x: Tensor, edges: Tensor) -> Tensor:
        return self.linear(torch.cat((x, neighbor_mean(x, edges)), dim=1)).relu()


class GraphSAGE(nn.Module):
    def __init__(self):
        super().__init__()
        self.first = SageLayer(len(FEATURES), HIDDEN)
        self.second = SageLayer(HIDDEN, HIDDEN)
        self.head = nn.Linear(HIDDEN, 2)

    def encode(self, g: Graph) -> Tensor:
        h = self.first(g.x, g.edges)
        return self.second(h, g.edges).index_select(0, g.cells)

    def forward(self, g: Graph) -> Tensor:
        return self.head(self.encode(g))


class CellMLP(nn.Module):
    """Similar parameter count and depth, with no neighbor messages."""

    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(len(FEATURES), 46),
            nn.ReLU(),
            nn.Linear(46, 46),
            nn.ReLU(),
            nn.Linear(46, 2),
        )

    def forward(self, g: Graph) -> Tensor:
        return self.layers(g.x.index_select(0, g.cells))
