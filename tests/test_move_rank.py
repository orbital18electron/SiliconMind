from dataclasses import replace

import pytest

from siliconmind.alternatives import candidates
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.placement import validate


def circuit():
    cells = (Macro("a", 1, 1, 0, 0), Macro("b", 1, 1, 6, 0), Macro("c", 1, 1, 5, 0))
    return Circuit(7, 1, cells, (Net(tuple(Pin(m.name, 0, 0) for m in cells), 3),))


def test_three_destinations_fixed_source_and_edges():
    c = circuit()
    i, moves = candidates(c, "u0/Q", 94000)
    assert i == 0 and len({m.origin for m in moves}) == 3
    assert (i, moves) == candidates(c, "u0/Q", 94000)
    for m in moves:
        assert m.name == "a" and 0 < m.x < 5 and m.y == 0
        validate(replace(c, macros=(m, *c.macros[1:])))
    with pytest.raises(ValueError, match="No critical cell"):
        candidates(Circuit(1, 1, (c.macros[0],), ()), "u0/Q", 1)


def test_move_features_restore_layout_and_ignore_timing_weights():
    pytest.importorskip("torch")
    from siliconmind.move_rank import features

    c = circuit()
    a = c.macros[0]
    layout = {m.name: m for m in c.macros}
    rows = features(c, a, [replace(a, x=4), replace(a, x=1)], c.nets, layout)
    assert rows[0] == pytest.approx((4.5 / 7, 0.5, 1 / 7, 0, 4 / 7, 0, 2 / 8))
    assert rows[1][-1] == pytest.approx(5 / 8)
    assert layout["a"] == a


def test_pair_labels_hold_overflow_ties_and_regret():
    torch = pytest.importorskip("torch")
    from siliconmind.move_rank import comparisons, outcome, summarize

    r = {"setup_ns": 0.01, "hold_ns": 0.02, "overflow": 0}
    assert outcome(r) > outcome(dict(r, setup_ns=0.1, hold_ns=-0.001))
    assert outcome(r) > outcome(dict(r, setup_ns=0.1, overflow=1))
    groups = [[r, dict(r, setup_ns=0.04), r]]
    assert comparisons(groups).tolist() == [[0, 0], [1, 1], [0, 2]]
    result = summarize(groups, torch.tensor([[1.0, 1.0, 0.0]]))
    assert result["top"] == 0 and result["accuracy"] == 0.75
    assert result["setup_gap_ps"] == pytest.approx(30.0)
    with pytest.raises(ValueError, match="non-tied"):
        comparisons([[r, r, r]])


def test_live_ranking_uses_learned_coefficients():
    torch = pytest.importorskip("torch")
    from siliconmind.move_rank import MoveRank, predictor

    c = circuit()
    model = MoveRank()
    with torch.no_grad():
        for p in model.parameters():
            p.zero_()
        model.head.bias[-1] = -1
    topo = torch.zeros(3, 6), torch.tensor([[0, 1], [1, 2]])
    a = c.macros[0]
    options = [replace(a, x=1), replace(a, x=4)]
    layout = {m.name: m for m in c.macros}
    assert predictor(model, c, topo)(a, options, c.nets, layout) == options[1]
    with torch.no_grad():
        model.head.bias[-1] = 1
    assert predictor(model, c, topo)(a, options, c.nets, layout) == options[0]
