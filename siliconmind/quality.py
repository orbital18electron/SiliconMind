"""GraphSAGE regression on measured objective changes for legal relocations."""

import json
from copy import deepcopy
from pathlib import Path
from random import Random

import torch
from torch import nn

from .dataset import verify_dataset
from .learning import write_json
from .model import Circuit
from .moves import WIDTH, Choice, candidates, features, preview
from .netlist import digest
from .objective import DEFAULT, Grid, score
from .sage import FEATURES, HIDDEN, GraphSAGE, batch, graph

TASK = "relocation-delta-v1"


class Quality(GraphSAGE):
    def __init__(self):
        super().__init__()
        self.head = nn.Sequential(
            nn.Linear(HIDDEN + 14, 48),
            nn.ReLU(),
            nn.Linear(48, 24),
            nn.ReLU(),
            nn.Linear(24, 1),
        )

    def forward(self, g, cells, inputs):
        h = self.encode(g)[cells]
        return self.head(torch.cat((h, inputs), dim=-1)).reshape(-1, WIDTH)


class LocalQuality(Quality):
    """Feature-only control, with the same head and zero graph embedding."""

    def encode(self, g):
        return g.x.new_zeros((len(g.cells), HIDDEN))


def sample(c, ref, rng, count=40):
    grid = Grid(c)
    initial = score(grid.metrics(), ref)
    layout = {m.name: m for m in c.macros}
    incident = {k: [] for k in layout}
    for i, net in enumerate(c.nets):
        for key in {p.macro for p in net.pins}:
            incident[key].append(i)
    groups = []
    for _ in range(4 * count):
        cell = rng.randrange(len(layout))
        m = c.macros[cell]
        moves, _ = candidates(c, layout, m, rng)
        if len(moves) != WIDTH:
            continue
        nets = incident[m.name]
        deltas = [preview(grid, layout, nets, b, ref) - initial for b in moves]
        groups.append(Choice(cell, features(grid, layout, nets, moves), deltas))
        if len(groups) == count:
            break
    if not groups:
        raise ValueError("No complete legal move groups in snapshot")
    return groups


def pack(items):
    graphs = []
    cells = []
    inputs = []
    targets = []
    sizes = []
    offset = 0
    for c, groups in items:
        graphs.append(graph(c))
        for group in groups:
            cells.extend([offset + group.cell] * WIDTH)
            inputs.extend(group.inputs)
            targets.append(group.deltas)
            sizes.append([len(c.macros)])
        offset += len(c.macros)
    return (
        (batch(graphs), torch.tensor(cells), torch.tensor(inputs)),
        torch.tensor(targets),
        torch.tensor(sizes),
    )


@torch.no_grad()
def evaluate(model, data):
    args, y, n = data
    pred = model(*args) / n
    chosen = y.gather(1, pred.argmin(1, keepdim=True))
    best = y.min(1, keepdim=True).values
    return {
        "groups": len(y),
        "mae": (pred - y).abs().mean().item(),
        "zero_mae": y.abs().mean().item(),
        "best_fraction": (chosen == best).float().mean().item(),
        "selected_delta": chosen.mean().item(),
        "random_delta": y.mean().item(),
        "best_delta": best.mean().item(),
    }


def train_quality(root: Path, output: Path, seed=42, epochs=150, *, local=False):
    if output.exists() or epochs < 1:
        raise ValueError("Use a fresh directory and positive epoch count")
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    verify_dataset(root)
    manifest = root / "manifest.jsonl"
    splits = {"train": [], "validation": [], "test": []}
    for row in map(json.loads, manifest.read_text().splitlines()):
        paths = {
            a["algorithm"]: root / row["id"] / a["placement"]
            for a in row["labels"]
            if "placement" in a
        }
        if not {"random", "multi"} <= paths.keys():
            raise ValueError("Need random and multi snapshots")
        start = Circuit.load(paths["random"])
        ref = Grid(start).metrics()
        for tag, c in (("random", start), ("multi", Circuit.load(paths["multi"]))):
            rng = Random(f"{seed}-{row['id']}-{tag}")
            splits[row["split"]].append((c, sample(c, ref, rng)))
    if not all(splits.values()):
        raise ValueError("Need train, validation and test circuits")
    training = pack(splits["train"])
    validation = pack(splits["validation"])
    model = LocalQuality() if local else Quality()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.005)
    best = float("inf")
    history = []
    args, y, n = training
    goal = y * n
    for epoch in range(1, epochs + 1):
        optimizer.zero_grad()
        pred = model(*args)
        error = pred - goal
        loss = (
            error.square().mean()
            + (error - error.mean(1, keepdim=True)).square().mean()
        )
        loss.backward()
        optimizer.step()
        val = evaluate(model, validation)
        history.append({"epoch": epoch, "loss": loss.item(), **val})
        if val["selected_delta"] < best:
            best = val["selected_delta"]
            state = deepcopy(model.state_dict())
            selected = epoch
    model.load_state_dict(state)
    test = evaluate(model, pack(splits["test"]))
    meta = {
        "task": TASK,
        "local": local,
        "features": FEATURES,
        "objective": DEFAULT,
        "manifest": digest(manifest),
        "seed": seed,
        "epoch": selected,
        "torch": str(torch.__version__),
        "circuits": {k: len(v) // 2 for k, v in splits.items()},
    }
    output.mkdir(parents=True)
    write_json(
        output / "quality.json",
        {**meta, "weights": {k: v.tolist() for k, v in state.items()}},
    )
    write_json(
        output / "report.json",
        {**meta, "training_groups": len(y), "history": history, "test": test},
    )
    print(selected, len(y), test)


def load_quality(path: Path, *, local=False):
    torch.set_num_threads(1)
    data = json.loads(path.read_text())
    model = LocalQuality() if local else Quality()
    try:
        if (
            data["task"] != TASK
            or data["local"] is not local
            or data["features"] != list(FEATURES)
            or data["objective"] != list(DEFAULT)
        ):
            raise ValueError("Incompatible move quality checkpoint")
        params = {
            k: torch.tensor(v, dtype=torch.float32) for k, v in data["weights"].items()
        }
        if not all(torch.isfinite(v).all() for v in params.values()):
            raise ValueError("Non-finite parameters")
        model.load_state_dict(params)
    except (KeyError, RuntimeError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid move quality checkpoint") from exc
    return model.eval()


@torch.inference_mode()
def predictor(model, c):
    if isinstance(model, LocalQuality):
        embeddings = torch.zeros((len(c.macros), HIDDEN))
    else:
        embeddings = model.encode(graph(c))
    index = {m.name: i for i, m in enumerate(c.macros)}

    @torch.inference_mode()
    def predict(name, rows):
        h = embeddings[index[name]].expand(len(rows), -1)
        inputs = torch.cat((h, torch.tensor(rows, dtype=torch.float32)), dim=1)
        return (model.head(inputs).flatten() / len(index)).tolist()

    return predict


@torch.inference_mode()
def batch_predictor(model, c):
    """Score variable-length groups with one call to the trained head."""
    embeddings = model.encode(graph(c))
    index = {m.name: i for i, m in enumerate(c.macros)}

    @torch.inference_mode()
    def predict(groups):
        ids = []
        inputs = []
        for name, rows in groups:
            ids.extend([index[name]] * len(rows))
            inputs.extend(rows)
        h = embeddings.index_select(0, torch.tensor(ids, dtype=torch.long))
        x = torch.cat((h, torch.tensor(inputs, dtype=torch.float32)), dim=1)
        values = (model.head(x).flatten() / len(index)).tolist()
        start = 0
        results = []
        for _, rows in groups:
            results.append(values[start : start + len(rows)])
            start += len(rows)
        return results

    return predict
