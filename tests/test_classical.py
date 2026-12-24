import csv

import pytest

from siliconmind.classical import ALGORITHMS, _cost, bottom_left, refine, solve
from siliconmind.cli import main
from siliconmind.generate import MODES, generate
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.placement import hpwl, place, validate


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("method", ALGORITHMS)
def test_methods(mode, method):
    design = generate(12, mode, 7)
    result = solve(design, 42, method)
    validate(result)
    assert result == solve(design, 42, method)
    assert result.nets == design.nets
    assert [(m.name, m.width, m.height) for m in result.macros] == [
        (m.name, m.width, m.height) for m in design.macros
    ]
    assert all(m.x is None for m in design.macros)
    if method in ("greedy", "anneal"):
        assert hpwl(result) <= hpwl(place(design, 42))


def test_v01_baseline():
    design = generate(24, "hierarchical", 7)
    assert solve(design, 42) == place(design, 42)
    assert hpwl(solve(design, 42)) == 4656
    for method in ALGORITHMS[1:]:
        assert hpwl(solve(design, 42, method)) < 4656


def test_bottom_left_ties():
    c = Circuit(6, 5, (Macro("a", 3, 3), Macro("b", 3, 3), Macro("c", 5, 1)), ())
    assert [m.origin for m in bottom_left(c).macros] == [(0, 0), (3, 0), (0, 3)]
    with pytest.raises(ValueError, match="could not fit"):
        bottom_left(Circuit(5, 5, c.macros, ()))


@pytest.mark.parametrize("anneal", [True, False])
def test_weighted_shared_net(anneal):
    macros = (Macro("a", 2, 3, 0, 0), Macro("b", 3, 2, 15, 12))
    net = Net((Pin("a", 0, 0), Pin("a", 1, 2), Pin("b", 2, 1)), 2.5)
    c = Circuit(20, 20, macros, (net,))
    assert _cost(net, {m.name: m for m in macros}) == hpwl(c) == 75
    result = refine(c, 8, anneal)
    validate(result)
    assert hpwl(result) < hpwl(c)
    with pytest.raises(ValueError):
        refine(c, 1, anneal, 0)


def test_benchmark(tmp_path, capsys):
    path = tmp_path / "report.csv"
    main(["benchmark", str(path), "--sizes", "8", "--trials", "1"])
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 * len(ALGORITHMS)
    assert all(not row["error"] and float(row["milliseconds"]) >= 0 for row in rows)
    assert "3 complete cases" in capsys.readouterr().out


def test_failure_recorded(tmp_path, monkeypatch, capsys):
    def fail(*args):
        raise ValueError("could not fit")

    monkeypatch.setattr("siliconmind.benchmark.solve", fail)
    path = tmp_path / "report.csv"
    main(["benchmark", str(path), "--sizes", "4", "--trials", "1"])
    assert path.read_text().count("could not fit") == 3 * len(ALGORITHMS)
    assert "0 complete cases" in capsys.readouterr().out


def test_select_algorithm(tmp_path):
    source, out = tmp_path / "in.json", tmp_path / "out.json"
    c = generate(8, "clustered", 4)
    c.save(source)
    main(["place", str(source), str(out), "--algorithm", "greedy", "--seed", "9"])
    assert Circuit.load(out) == solve(c, 9, "greedy")


def test_compare(tmp_path):
    src, png = tmp_path / "in.json", tmp_path / "compare.png"
    generate(5, "random", 7).save(src)
    main(["compare", str(src), str(png), "--seed", "42"])
    assert png.read_bytes().startswith(b"\x89PNG")
