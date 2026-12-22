from dataclasses import replace

import pytest

from siliconmind.hybrid import search
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.placement import validate

torch = pytest.importorskip("torch")
from siliconmind.move_rank import features
from siliconmind.residual import CAP, Predictor, Residual, scores


def fixture():
    a, b, c = Macro("a", 1, 1, 5, 0), Macro("b", 1, 1, 0, 0), Macro("c", 1, 1, 9, 0)
    nets = tuple(
        Net((Pin("a", 0, 0), Pin(n, 0, 0)), w) for n, w in (("b", 1), ("c", 3))
    )
    circuit = Circuit(10, 1, (a, b, c), nets)
    topo = torch.zeros(3, 6), torch.tensor([[0, 1], [1, 2]])
    return circuit, topo


def test_zero_head_matches_timing_weighted_span():
    c, topo = fixture()
    a = c.macros[0]
    layout = {m.name: m for m in c.macros}
    moves = [replace(a, x=1), replace(a, x=8)]
    rows = features(c, a, moves, c.nets, layout, weighted=True)
    assert [r[-1] for r in rows] == pytest.approx([25 / 44, 11 / 44])
    rank = Predictor(Residual(), c, topo)
    assert rank(a, moves, c.nets, layout) == moves[1]
    assert rank.overrides == 0 and layout["a"] == a


def test_correction_changes_a_close_choice_but_cannot_reverse_a_large_gap():
    x = torch.zeros(1, 3, 7)
    x[0, :, 0] = torch.tensor([-1.0, 1.0, 1.0])
    x[0, :, 6] = torch.tensor([0.0, 0.01, 0.1])
    w = torch.full((1, 6), 10.0)
    v = scores(w, x)
    assert v.argmax().item() == 1 and v[0, 0] > v[0, 2]
    assert (v + x[:, :, 6]).abs().max() <= CAP + 1e-7
    assert torch.equal(scores(torch.zeros_like(w), x), -x[:, :, 6])


def test_runtime_agrees_with_tensor_computation_and_counts_override():
    c, topo = fixture()
    c = replace(c, nets=(c.nets[0], replace(c.nets[1], weight=1.01)))
    model = Residual()
    with torch.no_grad():
        model.head.bias[0] = -2.0
    rank = Predictor(model, c, topo)
    a = c.macros[0]
    layout = {m.name: m for m in c.macros}
    moves = [replace(a, x=8), replace(a, x=1)]
    rows = features(c, a, moves, c.nets, layout, weighted=True)
    assert rows[0][-1] < rows[1][-1]
    tensor = scores(torch.tensor([rank.coeff[a.name]]), torch.tensor([rows]))
    assert tensor.argmax() == 1
    assert rank(a, moves, c.nets, layout) == moves[1] and rank.overrides == 1


def test_refresh_once_with_seeded_search():
    c, topo = fixture()
    rank = Predictor(Residual(), c, topo)
    result, ctrl = search(c, 62, {m.name: 0.0 for m in c.macros}, None, rank)
    validate(result)
    assert ctrl.refreshes == 1
    assert ctrl.ranked > 0 and rank.overrides == 0
