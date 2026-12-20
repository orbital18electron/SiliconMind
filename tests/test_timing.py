import pytest

from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.objective import Grid
from siliconmind.timing import compare, critical_cells, path_weights, weighted


def test_setup_weights_and_physical_length():
    report = """Startpoint: u0
n42 (net)
n7 (net)
data arrival time
p3 (net)
Startpoint: u1
n42 (net)
p4 (net)
data arrival time
"""
    assert path_weights(report, [42, 7, 3, 4]) == pytest.approx([1, 1, 0, 2**-0.5])
    with pytest.raises(ValueError):
        path_weights(report, [9])
    c = Circuit(
        10,
        10,
        (Macro("a", 1, 1, 0, 0), Macro("b", 1, 1, 4, 5), Macro("c", 1, 1, 6, 1)),
        (Net(tuple(Pin(n, 0, 0) for n in "abc")),),
    )
    target = weighted(c, [1])
    assert target.nets[0].pins == c.nets[0].pins
    assert Grid(c).metrics().hpwl == 11
    assert Grid(target).metrics().hpwl == 44
    with pytest.raises(ValueError):
        weighted(c, [])


def test_path_labels_ignore_capture_and_clock():
    text = "u0/CK u2/Q u3/ZN u1/D data arrival time u0/Q"
    assert critical_cells(text, 4) == [0, 1, 1, 1]
    with pytest.raises(ValueError):
        critical_cells(text, 3)


def test_paired():
    def row(method, seed, wire, slack):
        return {
            "design": "example",
            "seed": seed,
            "method": method,
            "wire_um": wire,
            "setup_ns": slack,
            "hold_ns": 0,
            "attempts": 1,
        }

    rows = [
        row("a", 2, 90, -0.3),
        row("b", 3, 200, 0),
        row("a", 3, 240, 0.1),
        row("b", 2, 100, -0.5),
    ]
    out = compare(rows, "a", "b")
    assert out["wire_pct"] == pytest.approx(5)
    assert out["setup_ps"] == pytest.approx(150)
    assert out["setup_wins"] == 2
    assert out["wire_wins"] == 1
    for bad in [
        rows[:-1],
        rows + rows[:1],
        [dict(rows[0], error="failure"), *rows[1:]],
    ]:
        with pytest.raises(ValueError):
            compare(bad, "a", "b")


def test_training_excludes_benchmark(tmp_path):
    import json

    pytest.importorskip("torch")
    from siliconmind.timing import fit

    (tmp_path / "summary.json").write_text(
        json.dumps({"settings": {"designs": {"train": "hash"}}, "rows": [{}]})
    )
    for designs in ({"train": "other"}, {"alias": "hash"}):
        with pytest.raises(ValueError, match="separate"):
            fit(tmp_path, designs, tmp_path)


def test_timing_and_gasa_share_objective(monkeypatch):
    from siliconmind import timing

    c = Circuit(
        10,
        10,
        (Macro("a", 1, 1), Macro("b", 1, 1)),
        (Net((Pin("a", 0, 0), Pin("b", 0, 0))),),
    )
    predictor = object()
    seen = []

    def fake(target, seed, model, budget):
        seen.append((target.nets[0].weight, model, seed, budget.seconds))
        budget.attempts = 3
        return target, None

    monkeypatch.setattr(timing, "efficient", fake)
    for m in ["indexed-sa", "timing-sa", "timing-gasa"]:
        result, _, attempts = timing.solve(c, 42, m, [1], predictor, None, 1.5)
        assert result.nets == c.nets and attempts == 3
    assert seen == [(1, None, 42, 1.5), (4, None, 42, 1.5), (4, predictor, 42, 1.5)]
