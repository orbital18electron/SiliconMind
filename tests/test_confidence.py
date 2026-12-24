from dataclasses import replace
from math import log

import pytest

from siliconmind.model import Circuit, Macro, Net, Pin

torch = pytest.importorskip("torch")
from siliconmind.confidence import (
    Challenger,
    FirstOverride,
    contrasts,
    decide,
    report,
    split,
    threshold,
)


def test_exclude_baseline_and_abstain_at_cutoff():
    assert decide(0, [99, 0.6, 0.4], 0.6) == 0
    assert decide(0, [99, 0.6, 0.4], 0.5) == 1
    assert decide(1, [-1, 50], 0) == 1
    logits = torch.tensor([[99.0, 0.4, 0.2], [1.4, 99.0, 1.0]])
    assert threshold(logits, [0, 1]).item() == pytest.approx(1.3)
    assert threshold(-logits, [0, 1]).item() == pytest.approx(log(55 / 45))
    assert logits[0, 0] == 99
    assert [split(k) for k in ("gcd", "distance", "timer")] == [
        "fit",
        "calibration",
        "test",
    ]


def test_deltas_and_intercept():
    b, x = contrasts([(1.0, 0.3), (0.0, 0.1), (0.2, 0.1)])
    assert b == 1
    assert x[0] == pytest.approx([1.0, 2.0, 1.0])
    assert x[1] == [0.0, 0.0, 1.0]


def test_live_score_gates_and_refreshes():
    a = Macro("a", 1, 1, 1, 0)
    b = Macro("b", 1, 1, 9, 0)
    c = Circuit(10, 1, (a, b), (Net((Pin("a", 0, 0), Pin("b", 0, 0)), 3),))
    model = Challenger()
    with torch.no_grad():
        model.head.weight.zero_()
        model.head.bias.zero_()
        model.head.bias[-1] = 0.3
        model.cutoff.fill_(0.5)
    rank = FirstOverride(model, c, (torch.zeros(2, 6), torch.tensor([[0], [1]])))
    layout = {"a": a, "b": b}
    moves = [replace(a, x=2), replace(a, x=8)]
    assert rank(a, moves, c.nets, layout) == moves[1]
    assert (rank.suggested, rank.overrides) == (1, 0)
    with torch.no_grad():
        model.head.bias[-1] = 0.7
    rank.refresh(c)
    assert rank(a, moves, c.nets, layout) == moves[0]
    assert (rank.suggested, rank.overrides) == (2, 1)
    assert rank.event == (c, moves[1], moves[0])
    rank(a, list(reversed(moves)), c.nets, layout)
    assert rank.event == (c, moves[1], moves[0])
    assert layout["a"] == a


def test_held_out_metrics_include_ties_and_unchanged_choices():
    r = {"overflow": 0, "hold_ns": 0.01, "setup_ns": 0.02}
    rows = [r, dict(r, setup_ns=0.026), dict(r, setup_ns=0.01)]
    m = report([rows, rows, rows, [r, r, r]], [0] * 4, [1, 2, 0, 1])
    assert m == pytest.approx(
        {
            "top": 2,
            "improved": 1,
            "worsened": 1,
            "overrides": 3,
            "gain_ps": -1,
            "setup_gap_ps": 5.5,
        }
    )
