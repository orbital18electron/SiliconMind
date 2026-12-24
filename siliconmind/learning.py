"""Supervised imitation of greedy displacements, with circuit-level evaluation."""

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

import torch
from torch import Tensor, nn

from .dataset import verify_dataset
from .model import Circuit
from .netlist import digest
from .placement import validate
from .sage import FEATURES, CellMLP, Graph, GraphSAGE, batch, graph


@dataclass
class Example:
    name: str
    source: str
    inputs: Graph
    target: Tensor


def displacement(initial: Circuit, goal: Circuit) -> Tensor:
    return torch.tensor(
        [
            [
                (b.origin[0] - a.origin[0]) / initial.width,
                (b.origin[1] - a.origin[1]) / initial.height,
            ]
            for a, b in zip(initial.macros, goal.macros, strict=True)
        ],
        dtype=torch.float32,
    )


def examples(root: Path, target: str = "greedy") -> dict[str, list[Example]]:
    if target not in ("greedy", "multi"):
        raise ValueError("Unknown placement teacher")
    verify_dataset(root)
    groups: dict[str, list[Example]] = {"train": [], "validation": [], "test": []}
    for line in (root / "manifest.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        paths = {
            label["algorithm"]: root / row["id"] / label["placement"]
            for label in row["labels"]
            if "placement" in label
        }
        if not {"random", target} <= paths.keys():
            raise ValueError(f"{row['id']} needs legal random and {target} placements")
        start = Circuit.load(paths["random"])
        goal = Circuit.load(paths[target])
        groups[row["split"]].append(
            Example(row["id"], row["format"], graph(start), displacement(start, goal))
        )
    if not all(groups.values()):
        raise ValueError(
            "Need train, validation and test circuits. Generate with --count 10 or more."
        )
    return groups


def pack(items: list[Example]) -> tuple[Graph, Tensor, Tensor]:
    # Give each design equal weight regardless of its cell count.
    return (
        batch([item.inputs for item in items]),
        torch.cat([item.target for item in items]),
        torch.cat(
            [
                torch.full((len(item.target),), 1 / (len(items) * len(item.target)))
                for item in items
            ]
        ),
    )


def loss(model: nn.Module, data: tuple[Graph, Tensor, Tensor]) -> Tensor:
    g, y, w = data
    return ((model(g) - y).square().mean(dim=1) * w).sum()


def fit(
    model: nn.Module, training: list[Example], validation: list[Example], epochs: int
) -> dict:
    train = pack(training)
    val = pack(validation)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01)
    history = []
    best = float("inf")
    best_epoch = 0
    best_state = deepcopy(model.state_dict())
    for epoch in range(1, epochs + 1):
        model.train()
        optimizer.zero_grad()
        objective = loss(model, train)
        objective.backward()
        optimizer.step()
        model.eval()
        with torch.no_grad():
            train_mse = loss(model, train).item()
            val_mse = loss(model, val).item()
        history.append(
            {"epoch": epoch, "train_mse": train_mse, "validation_mse": val_mse}
        )
        if val_mse < best:
            best = val_mse
            best_epoch = epoch
            best_state = deepcopy(model.state_dict())
    model.load_state_dict(best_state)
    return {
        "epoch": best_epoch,
        "parameters": sum(p.numel() for p in model.parameters()),
        "history": history,
    }


@torch.no_grad()
def evaluate(models: dict[str, nn.Module], items: list[Example]) -> dict:
    rows = []
    for item in items:
        predictions = {key: model(item.inputs) for key, model in models.items()}
        predictions["no_move"] = torch.zeros_like(item.target)
        predictions["center"] = -item.inputs.x[item.inputs.cells, 1:3]
        errors = {
            key: (pred - item.target).abs().mean().item()
            for key, pred in predictions.items()
        }
        rows.append({"id": item.name, "source": item.source, "mae": errors})
    summary = {}
    for group in ["all", *sorted({i.source for i in items})]:
        subset = [r for r in rows if group == "all" or r["source"] == group]
        summary[group] = {
            key: mean(r["mae"][key] for r in subset) for key in subset[0]["mae"]
        }
    return {"by_circuit": rows, "mean_mae": summary}


def write_json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def train(root: Path, output: Path, seed: int = 42, epochs: int = 150) -> None:
    if epochs < 1 or output.exists():
        raise ValueError("Choose a new output directory and a positive epoch count")
    groups = examples(root)
    torch.set_num_threads(1)
    models = {}
    training = {}
    for name, kind in [("sage", GraphSAGE), ("mlp", CellMLP)]:
        torch.manual_seed(seed)
        model = kind()
        training[name] = fit(model, groups["train"], groups["validation"], epochs)
        models[name] = model
        print(f"{name} selected epoch {training[name]['epoch']}")
    report = {
        "seed": seed,
        "epochs": epochs,
        "torch": str(torch.__version__),
        "manifest_sha256": digest(root / "manifest.jsonl"),
        "splits": {k: len(v) for k, v in groups.items()},
        "training": training,
        "test": evaluate(models, groups["test"]),
    }
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "report.json", report)
    write_json(
        output / "sage.json",
        {
            "task": "greedy-displacement-v1",
            "features": FEATURES,
            "weights": {k: v.tolist() for k, v in models["sage"].state_dict().items()},
        },
    )
    from .plot import plot_learning

    plot_learning(report, output / "learning.png")
    print(json.dumps(report["test"]["mean_mae"], indent=2))


def load_model(path: Path) -> GraphSAGE:
    data = json.loads(path.read_text(encoding="utf8"))
    return decode_model(data)


def decode_model(data: dict, task: str = "greedy-displacement-v1") -> GraphSAGE:
    model = GraphSAGE()
    try:
        if data["task"] != task or data["features"] != list(FEATURES):
            raise ValueError("Unsupported GraphSAGE checkpoint")
        tensors = {
            k: torch.tensor(v, dtype=torch.float32) for k, v in data["weights"].items()
        }
        if not all(torch.isfinite(t).all() for t in tensors.values()):
            raise ValueError("Non-finite model parameters")
        model.load_state_dict(tensors)
    except (KeyError, RuntimeError, TypeError, AttributeError) as exc:
        raise ValueError(f"Invalid GraphSAGE weights: {exc}") from exc
    return model.eval()


@torch.no_grad()
def predict(source: Path, checkpoint: Path, output: Path) -> None:
    c = Circuit.load(source)
    validate(c)
    model = load_model(checkpoint)
    h = model.encode(graph(c))
    moves = model.head(h)
    write_json(
        output,
        {
            "input_sha256": digest(source),
            "model_sha256": digest(checkpoint),
            "units": "fractions of die width and height",
            "cells": [
                {"name": m.name, "dx": dx, "dy": dy, "embedding": embedding}
                for m, (dx, dy), embedding in zip(
                    c.macros, moves.tolist(), h.tolist(), strict=True
                )
            ],
        },
    )
    print(
        f"Exported {len(c.macros)} embeddings and move suggestions. Legality is not guaranteed."
    )


MULTI_TASK = "multi-displacement-v1"


def train_ensemble(root: Path, output: Path, seed: int = 42, epochs: int = 150) -> None:
    """Fit independent initializations against the same multi-objective teacher."""
    if epochs < 1 or output.exists():
        raise ValueError("Choose a new output directory and a positive epoch count")
    groups = examples(root, "multi")
    torch.set_num_threads(1)
    members = []
    histories = []
    models = {}
    for i in range(3):
        torch.manual_seed(seed + i)
        model = GraphSAGE()
        run = fit(model, groups["train"], groups["validation"], epochs)
        histories.append(run)
        members.append(
            {
                "task": MULTI_TASK,
                "features": FEATURES,
                "seed": seed + i,
                "weights": {k: v.tolist() for k, v in model.state_dict().items()},
            }
        )
        models[str(seed + i)] = model
        print(f"Seed {seed + i}, selected epoch {run['epoch']}", flush=True)
    summary = json.loads((root / "summary.json").read_text())
    meta = {
        "task": MULTI_TASK,
        "manifest_sha256": digest(root / "manifest.jsonl"),
        "objective_weights": summary["weights"],
        "seeds": [seed + i for i in range(3)],
        "torch": str(torch.__version__),
    }
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "ensemble.json", {**meta, "members": members})
    write_json(
        output / "report.json",
        {**meta, "training": histories, "test": evaluate(models, groups["test"])},
    )
