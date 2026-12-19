"""Graph construction, message passing, split integrity and saved model tests."""

import json
from dataclasses import replace

import pytest

torch = pytest.importorskip("torch")
from siliconmind.cli import main
from siliconmind.dataset import build_dataset
from siliconmind.learning import (
    Example,
    displacement,
    examples,
    fit,
    load_model,
    loss,
    pack,
)
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.sage import GraphSAGE, batch, graph, neighbor_mean


@pytest.fixture
def design():
    macros = tuple(Macro(str(i), 2, 2, i * 3, 0) for i in range(4))
    net = Net((Pin("0", 0, 0), Pin("0", 1, 1), Pin("1", 1, 1), Pin("2", 1, 1)))
    return Circuit(12, 6, macros, (net,))


def test_incidence_mean_and_isolate(design):
    g = graph(design)
    assert g.x.shape == (5, 7)
    assert g.edges.shape == (2, 6)
    averages = neighbor_mean(torch.tensor([[1.0], [2.0], [6.0], [3.0], [8.0]]), g.edges)
    assert averages.flatten().tolist() == [8, 8, 8, 0, 3]
    empty = graph(replace(design, nets=()))
    assert torch.equal(neighbor_mean(empty.x, empty.edges), torch.zeros_like(empty.x))


def test_equivariance_and_batch_isolation(design):
    torch.manual_seed(12)
    model = GraphSAGE()
    a = graph(design)
    b = graph(replace(design, macros=design.macros[::-1]))
    assert model.encode(a).shape == (4, 32)
    torch.testing.assert_close(model(a), model(b).flip(0))
    torch.testing.assert_close(model(batch([a, b])), torch.cat([model(a), model(b)]))


def test_displacement_and_weighting(design):
    shifted = replace(design, macros=tuple(replace(m, y=3) for m in design.macros))
    target = displacement(design, shifted)
    assert target.tolist() == [[0, 0.5]] * 4
    small = Circuit(12, 6, design.macros[:1], ())
    _, _, weights = pack(
        [
            Example("a", "x", graph(design), target),
            Example("b", "x", graph(small), target[:1]),
        ]
    )
    assert weights.tolist() == [0.125] * 4 + [0.5]


def test_gradients_and_best_epoch(design):
    torch.manual_seed(17)
    model = GraphSAGE()
    items = [Example("a", "x", graph(design), torch.tensor([[0.1, 0.2]] * 4))]
    data = pack(items)
    initial = loss(model, data).item()
    result = fit(model, items, items, 25)
    assert all(
        p.grad is not None and torch.isfinite(p.grad).all() for p in model.parameters()
    )
    best = min(result["history"], key=lambda row: row["validation_mse"])
    assert best["epoch"] == result["epoch"]
    assert loss(model, data).item() == pytest.approx(best["validation_mse"])
    assert best["validation_mse"] < initial


def test_training_round_trip(tmp_path):
    root = tmp_path / "data"
    build_dataset(root, (6,), 10, methods=("random", "greedy"))
    out = tmp_path / "model"
    main(["train-sage", str(root), str(out), "--epochs", "3"])
    report = json.loads((out / "report.json").read_text())
    assert report["splits"] == {"train": 24, "validation": 3, "test": 3}
    assert {r["id"] for r in report["test"]["by_circuit"]} == {
        f"{m}-6-16" for m in ("random", "clustered", "hierarchical")
    }
    checkpoint = out / "sage.json"
    output = out / "moves.json"
    main(
        [
            "predict-sage",
            str(root / "random-6-16/random.json"),
            str(checkpoint),
            str(output),
        ]
    )
    cells = json.loads(output.read_text())["cells"]
    assert len(cells) == 6 and len(cells[0]["embedding"]) == 32
    moves = torch.tensor([[m["dx"], m["dy"]] for m in cells])
    item = examples(root)["test"][0]
    assert (moves - item.target).abs().mean().item() == pytest.approx(
        report["test"]["by_circuit"][0]["mae"]["sage"]
    )
    with pytest.raises(SystemExit):
        main(["train-sage", str(root), str(out)])
    checkpoint.write_text("{}")
    with pytest.raises(ValueError):
        load_model(checkpoint)


def test_missing_labels_and_splits(tmp_path):
    root = tmp_path / "small"
    build_dataset(root, (6,), 1, methods=("random", "greedy"))
    with pytest.raises(ValueError, match="validation"):
        examples(root)
    other = tmp_path / "incomplete"
    build_dataset(other, (6,), 1, methods=("random",))
    with pytest.raises(ValueError, match="greedy"):
        examples(other)
