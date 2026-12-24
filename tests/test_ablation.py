import csv
import json
from math import hypot
from random import Random

import pytest

from siliconmind.ablation import METHODS, ablate, rotate, run
from siliconmind.ablation_report import effect, summarize
from siliconmind.cli import main
from siliconmind.generate import generate
from siliconmind.placement import place, validate
from siliconmind.refresh import improved


def predict(c):
    return {m.name: (0.1, -0.2, 0.5) for m in c.macros}


def test_rotation():
    c = place(generate(8, "random", 61), 9)
    rotated = rotate(predict, Random(9))(c)
    assert rotated != predict(c)
    for x, y, trust in rotated.values():
        assert hypot(x, y) == pytest.approx(hypot(0.1, 0.2))
        assert trust == 0.5


def test_no_network():
    c = generate(10, "clustered", 621)
    for name in ("random-1", "random-6", "adaptive-sa"):
        result, ctrl = run(c, 44, name, None, None)
        validate(result)
        if name == "random-1":
            assert ctrl.probes == ctrl.guided > 0
        elif name == "random-6":
            assert ctrl.guided < ctrl.probes <= 6 * ctrl.guided
            assert ctrl.guided == ctrl.guided_legal + ctrl.fallbacks
        assert result == run(c, 44, name, None, None)[0]


def test_interventions():
    c = generate(10, "hierarchical", 99)
    result, ctrl = run(c, 9, "full", predict, None)
    old, original = improved(c, 9, predict)
    assert result == old and ctrl.history == original.history
    assert ctrl.refreshes == 4 and ctrl.skipped > 0
    assert run(c, 9, "static", predict, None)[1].refreshes == 1
    one = run(c, 9, "learned-1", predict, None)[1]
    assert one.probes == one.guided
    for name, a, b in (
        ("single-open", None, predict),
        ("ensemble-open", predict, None),
    ):
        placed, control = run(c, 9, name, a, b)
        validate(placed)
        assert control.skipped == 0 and control.guided > 0


def test_pairing():
    pairs = {
        (case, seed): {"a": {"score": a}, "b": {"score": b}}
        for case, seed, a, b in [
            ("x", 1, 10, 8),
            ("x", 2, 20, 24),
            ("y", 3, 10, 8),
            ("y", 4, 20, 16),
        ]
    }
    result = effect(pairs, "a", "b")
    assert result["improvement_pct"] == 10
    assert result["wins"] == 3 and result["interval"] == [0, 20]


def test_command(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "siliconmind.ablation.load_ensemble", lambda path, **kw: predict
    )
    path = tmp_path / "fake"
    path.write_text("test")
    out = tmp_path / "results"
    main(
        [
            "ablate",
            str(out),
            "--ensemble",
            str(path),
            "--sizes",
            "5",
            "--trials",
            "1",
            "--starts",
            "2",
        ]
    )
    with (out / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 6 * len(METHODS)
    report = json.loads((out / "summary.json").read_text())
    assert report["synthetic"]["effects"]["guidance"]["pairs"] == 6
    with (out / "results.csv").open("w") as stream:
        stream.write("case,seed\n")
    with pytest.raises(ValueError, match="Incomplete"):
        summarize(out)
    with pytest.raises(ValueError, match="serially"):
        ablate(out, path, workers=2, timed=True)
