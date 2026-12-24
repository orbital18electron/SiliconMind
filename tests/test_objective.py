import csv
from math import sqrt

import pytest

from siliconmind.classical import solve
from siliconmind.cli import main
from siliconmind.generate import generate
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.objective import Grid, Metrics, score
from siliconmind.placement import hpwl, validate


def test_hand_computed_box_and_fill():
    # A weight-two box from (0,0) to (4,4) spans four bins of area four.
    c = Circuit(
        12,
        12,
        (Macro("a", 2, 2, 0, 0), Macro("b", 2, 2, 2, 2)),
        (Net((Pin("a", 0, 0), Pin("b", 2, 2)), 2),),
    )
    g = Grid(c)
    assert g.metrics() == pytest.approx((16, 1, sqrt(2 / 36 * (1 - 2 / 36))))
    assert g.fill[0] == g.fill[7] == 1
    assert sum(g.fill) == 2
    assert [i for i, d in enumerate(g.demand) if d] == [0, 1, 6, 7]


@pytest.mark.parametrize(
    "ends",
    [
        ((0, 12), (12, 12)),
        ((12, 0), (12, 12)),
        ((0, 0), (0, 12)),
        ((0, 0), (12, 0)),
        ((6, 6), (6, 6)),
    ],
)
def test_boundary_lines(ends):
    a, b = ends

    def block(name, point, limit):
        x, y = point
        u, v = min(x, limit), min(y, limit)
        return Macro(name, 1, 1, u, v), Pin(name, x - u, y - v)

    first, p = block("a", a, 11)
    second, q = block("b", b, 11)
    if a == b:
        second, q = Macro("b", 1, 1, 5, 5), Pin("b", 1, 1)
    c = Circuit(12, 12, (first, second), (Net((p, q)),))
    validate(c)
    g = Grid(c)
    assert sum(g.demand) * g.area == pytest.approx(hpwl(c))
    assert sum(x > 0 for x in g.demand) == (0 if a == b else 6)


def test_fractional_bins_and_rollback():
    c = solve(generate(24, "clustered", 7), 42)
    g = Grid(c)
    assert sum(g.demand) * g.area == pytest.approx(hpwl(c))
    assert sum(g.fill) * g.area == pytest.approx(
        sum(m.width * m.height for m in c.macros)
    )
    other = solve(c, 55)
    for design in (other, c):
        layout = {m.name: m for m in design.macros}
        g.update(layout, layout, list(range(len(c.nets))))
        expected = Grid(design)
        assert g.metrics() == pytest.approx(expected.metrics())
        assert g.fill == pytest.approx(expected.fill)
        assert g.demand == pytest.approx(expected.demand)


def test_relative_objective():
    assert score(Metrics(5, 2, 3), Metrics(10, 4, 3)) == pytest.approx(0.6)
    assert score(Metrics(5, 2, 3), Metrics(10, 4, 3), (0, 0, 9)) == 1
    assert score(Metrics(0, 0, 0), Metrics(0, 0, 0)) == 0


@pytest.mark.parametrize(
    "bad", [(0, 0, 0), (-1, 2, 1), (1, float("nan"), 1), (1, 1, float("inf"))]
)
def test_bad_weights(bad):
    with pytest.raises(ValueError):
        score(Metrics(1, 2, 3), Metrics(1, 2, 3), bad)


def test_no_nets():
    design = Circuit(6, 6, (Macro("a", 6, 6),), ())
    assert Grid(solve(design, 1, "multi")).metrics() == (0, 0, 0)


def test_multi_improves_score():
    c = generate(24, "hierarchical", 7)
    baseline = Grid(solve(c, 42)).metrics()
    result = solve(c, 42, "multi")
    validate(result)
    metrics = Grid(result).metrics()
    assert score(metrics, baseline) < score(baseline, baseline)
    assert metrics.hpwl == hpwl(result)
    assert solve(c, 42, "multi", (1, 0, 0)) == solve(c, 42, "greedy")


def test_cli_weights(tmp_path):
    path = tmp_path / "report.csv"
    main(
        [
            "benchmark",
            str(path),
            "--sizes",
            "6",
            "--trials",
            "1",
            "--weights",
            "0",
            "1",
            "0",
        ]
    )
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    for r in rows:
        if r["algorithm"] == "random":
            reference = float(r["congestion"])
        assert float(r["score"]) == pytest.approx(float(r["congestion"]) / reference)
        assert r["congestion_weight"] == "1.0"


def test_place_custom_weights(tmp_path, capsys):
    inp, out = tmp_path / "design.json", tmp_path / "layout.json"
    design = generate(10, "random", 7)
    design.save(inp)
    main(
        [
            "place",
            str(inp),
            str(out),
            "--algorithm",
            "multi",
            "--seed",
            "42",
            "--weights",
            "8",
            "1",
            "1",
        ]
    )
    assert Circuit.load(out) == solve(design, 42, "multi", (8, 1, 1))
    main(["check", str(out)])
    assert "Density RMS" in capsys.readouterr().out
