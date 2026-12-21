from random import Random

import pytest

from siliconmind.classical import _cost
from siliconmind.efficient import SpatialIndex
from siliconmind.hybrid import (
    Guided,
    deltas,
    diagnostics,
    priorities,
    search,
    training_medians,
)
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.placement import validate


def test_signed_change_and_guard_boundary():
    row = {
        "method": "control",
        "setup_ns": 0.070,
        "before_setup_ns": 0.080,
        "hold_ns": 0.005,
        "before_hold_ns": -0.020,
        "overflow": 0,
        "setup_delta_prediction_ns": -0.003,
        "hold_delta_prediction_ns": 0.024,
    }
    assert deltas(row) == pytest.approx([-0.010, 0.025])
    medians = training_medians([row, dict(row, setup_ns=0.082, hold_ns=0.009)])
    assert medians == pytest.approx({"setup": -0.004, "hold": 0.027})
    result = diagnostics([row, dict(row, overflow=1)], 0.070, 0.005, medians)
    assert result["setup_median_mae_ps"] == pytest.approx(6)
    assert result["hold_median_mae_ps"] == pytest.approx(2)
    assert result["guarded"] == {"control": 1}
    assert result["setup_mae_ps"] == pytest.approx(7)
    assert result["hold_mae_ps"] == pytest.approx(1)
    assert result["setup_zero_mae_ps"] == pytest.approx(10)
    assert result["hold_zero_mae_ps"] == pytest.approx(25)


def test_selective_proposals_preserve_layout_and_multi_pin_nets():
    a, b, d = Macro("a", 1, 1, 0, 0), Macro("b", 1, 1, 6, 0), Macro("d", 1, 1, 5, 0)
    net = Net(tuple(Pin(m.name, 0, 0) for m in (a, b, d)), 2)
    c = Circuit(7, 1, (a, b, d), (net,))
    layout = {m.name: m for m in c.macros}
    assert _cost(net, layout) == 12
    sta = priorities(c, [0.25])
    assert sta == {"a": 0.25, "b": 0.25, "d": 0.25}
    learned = priorities(c, [0.25], [0.75, -0.25, 0])
    assert learned == {"a": 1, "b": 0, "d": 0.25}
    ctrl = Guided(Random(0), Random(1), True, {}, model=learned)
    index = SpatialIndex(c)
    dest = ctrl.choose(a, c, layout, None, {"a": [0]}, index, 0, 0)
    assert layout["a"] == a
    assert dest.name == "a" and not index.blocked(dest, {"a"})
    assert _cost(net, dict(layout, a=dest)) < 12
    for priority in (sta, learned):
        placed, ctrl = search(c, 4, priority, None)
        validate(placed)
        assert placed.nets == c.nets and ctrl.guided > 0
        assert placed == search(c, 4, priority, None)[0]


def test_repair_model_batch_and_delta_scaling():
    torch = pytest.importorskip("torch")
    from siliconmind.repair_model import RepairSAGE, infer

    model = RepairSAGE()
    with torch.no_grad():
        for p in model.parameters():
            p.zero_()
        model.center.copy_(torch.tensor([0.02, 0.04]))
        model.scale.fill_(0.01)
        model.slack.bias.copy_(torch.tensor([-1.0, 2.0]))
    edges = torch.tensor([[0, 2], [1, 3]])
    paths, slack = model(torch.zeros((4, 10)), edges, [2, 2])
    assert paths.shape == (4, 2) and slack.shape == (2, 2)
    c = Circuit(2, 1, (Macro("a", 1, 1, 0, 0), Macro("b", 1, 1, 1, 0)), ())
    topo = torch.zeros((2, 6)), edges[:, :1]
    values, pred = infer(model, c, topo)
    assert pred == pytest.approx([0.01, 0.06])
    assert values == pytest.approx([0.5 * (0.5 + 0.73105858 - 0.11920292)] * 2)
