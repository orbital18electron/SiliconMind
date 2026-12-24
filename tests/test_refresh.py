import csv
import json
from random import Random

import pytest

from siliconmind.classical import Budget, solve
from siliconmind.cli import main
from siliconmind.generate import generate
from siliconmind.model import Circuit, Macro
from siliconmind.objective import Grid, score
from siliconmind.placement import place, validate
from siliconmind.refresh import Refreshed, consensus, improved


def towards_center(c):
    return {
        m.name: (
            (c.width / 2 - m.origin[0]) / c.width,
            (c.height / 2 - m.origin[1]) / c.height,
            0.75,
        )
        for m in c.macros
    }


def test_consensus():
    assert consensus([(0, 0)] * 3) == (0, 0, 0)
    assert consensus([(1, 0), (-1, 0), (0, 0)])[2] == 0
    assert consensus([(0.1, 0)] * 3)[2] > consensus([(0.2, 0), (0.1, 0), (0, 0)])[2]


def test_refreshed_search():
    seen = []

    def guide(c):
        validate(c)
        seen.append(c)
        return towards_center(c)

    c = generate(12, "clustered", 100)
    result, state = improved(c, 8, guide)
    validate(result)
    assert len(seen) == state.refreshes == 4
    assert seen[0] == place(c, 8) and seen[1] != seen[0]
    assert state.skipped > 0
    assert state.guided_legal + state.fallbacks == state.guided
    assert state.guided >= state.guided_legal >= state.guided_accepted > 0
    assert state.guided <= state.probes <= state.guided * 6
    assert state.history[-1]["best"] == pytest.approx(
        score(Grid(result).metrics(), Grid(seen[0]).metrics())
    )
    assert improved(c, 8, towards_center)[0] == result


def test_occupied_and_low_confidence():
    a, b = Macro("a", 2, 2, 0, 0), Macro("b", 2, 2, 2, 0)
    c = Circuit(4, 2, (a, b), ())
    ctrl = Refreshed(Random(1), Random(2), True, {"a": (2, 0)}, confidence={"a": 1})
    assert ctrl.redirect(a, c, 0, {"a": a, "b": b}) is None
    assert ctrl.fallbacks == 1 and ctrl.probes == 6
    ctrl.confidence["a"] = 0
    assert ctrl.redirect(a, c, 0, {"a": a, "b": b}) is None
    assert ctrl.skipped == 1 and ctrl.probes == 6


def test_bad_inference():
    c = generate(8, "random", 123)
    with pytest.raises(ValueError, match="Invalid ensemble"):
        improved(
            c, 1, lambda design: {m.name: (0, 0, float("nan")) for m in design.macros}
        )


def test_deadline(monkeypatch):
    clock = iter([0, 0.3, 0.5, 0.8, 1])
    monkeypatch.setattr("siliconmind.classical.perf_counter", lambda: next(clock))
    budget = Budget(0, 1)
    validate(solve(generate(6, "random", 9), 42, "multi", budget=budget))
    assert budget.attempts == 4


def test_study(tmp_path, monkeypatch):
    monkeypatch.setattr("siliconmind.study.load_ensemble", lambda _: towards_center)
    monkeypatch.setattr(
        "siliconmind.study.load_guide",
        lambda _: lambda c: {m.name: m.origin for m in c.macros},
    )
    p = tmp_path / "fake"
    p.write_text("dummy")
    out = tmp_path / "results"
    main(
        [
            "benchmark-061",
            str(out),
            "--checkpoint",
            str(p),
            "--ensemble",
            str(p),
            "--sizes",
            "6",
            "--trials",
            "1",
            "--ms-per-cell",
            "0.5",
        ]
    )
    with (out / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 48 and not any(r["error"] for r in rows)
    assert all(
        float(r["ms"]) >= float(r["budget_ms"]) for r in rows if r["regime"] == "time"
    )
    summary = json.loads((out / "summary.json").read_text())
    assert summary["time-synthetic"]["gasa"]["cases"] == 3


def test_train_and_use(tmp_path):
    pytest.importorskip("torch")
    from siliconmind.dataset import build_dataset
    from siliconmind.learning import displacement, examples
    from siliconmind.refresh import load_ensemble

    root = tmp_path / "d"
    build_dataset(root, (7,), 10, methods=("random", "multi"))
    items = examples(root, "multi")
    sample = root / items["train"][0].name
    assert items["train"][0].target.equal(
        displacement(
            Circuit.load(sample / "random.json"), Circuit.load(sample / "multi.json")
        )
    )
    out = tmp_path / "model"
    main(["train-sage", str(root), str(out), "--ensemble", "--epochs", "2"])
    ck = out / "ensemble.json"
    predict = load_ensemble(ck)
    assert len(predict(Circuit.load(sample / "random.json"))) == 7
    dst = tmp_path / "placed.json"
    main(
        [
            "place",
            str(sample / "circuit.json"),
            str(dst),
            "--seed",
            "3",
            "--algorithm",
            "gasa-061",
            "--checkpoint",
            str(ck),
        ]
    )
    validate(Circuit.load(dst))
    with pytest.raises(ValueError, match="three-member"):
        load_ensemble(out / "report.json")
