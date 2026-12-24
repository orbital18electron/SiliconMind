import csv
import json
from random import Random

import pytest

from siliconmind.cli import main
from siliconmind.experiment import METHODS
from siliconmind.gasa import VARIANTS, Annealer, optimize
from siliconmind.generate import generate
from siliconmind.model import Circuit
from siliconmind.objective import Grid, score
from siliconmind.placement import place, validate


def center(c):
    return {
        m.name: ((c.width - m.width) / 2, (c.height - m.height) / 2) for m in c.macros
    }


@pytest.mark.parametrize("method", VARIANTS)
def test_search(method):
    c = generate(12, "clustered", 12)
    start = place(c, 7)
    weights = (0.8, 0.15, 0.05)
    result, state = optimize(c, 7, center, weights, method)
    again, other = optimize(c, 7, center, weights, method)
    validate(result)
    assert result.nets == c.nets
    assert result == again and state.history == other.history
    assert state.history[-1]["step"] == 720
    assert state.guided >= state.guided_legal >= state.guided_accepted
    assert (state.guided > 0) == (method in ("guided-sa", "gasa"))
    best = [s["best"] for s in state.history]
    assert best == sorted(best, reverse=True)
    assert score(
        Grid(result).metrics(), Grid(start).metrics(), weights
    ) == pytest.approx(best[-1])
    assert best[-1] <= best[0]
    assert sum(r["uphill_accepted"] for r in state.history) > 0


def test_feedback():
    a = Annealer(Random(1), Random(2), True, {})
    assert a.accept(-1, 0, 10, False)
    assert not a.accept(1e6, 0, 10, False)
    a.record(10, 100, 10, 1, 1)
    assert a.scale > 1
    assert a.accept(1e-8, 0.1, 10, True)
    a.record(20, 100, 10, 1, 1)
    assert a.scale < 1
    assert a.guided_accepted == 1
    assert a.history[-1]["uphill"] == 1
    assert a.uphill == 0


def test_bad_guide():
    c = generate(5, "random", 11)
    with pytest.raises(ValueError, match="checkpoint"):
        optimize(c, 1, None)
    with pytest.raises(ValueError, match="targets"):
        optimize(c, 1, lambda _: {})
    with pytest.raises(ValueError, match="variant"):
        optimize(c, 1, None, variant="typo")


def test_benchmark_and_trace(tmp_path, monkeypatch):
    monkeypatch.setattr("siliconmind.experiment.load_guide", lambda _: center)
    monkeypatch.setattr("siliconmind.gasa.load_guide", lambda _: center)
    src = tmp_path / "input.json"
    generate(6, "random", 1001).save(src)
    output = tmp_path / "run"
    model = tmp_path / "fake"
    model.write_text("test")
    main(
        [
            "benchmark-gasa",
            str(output),
            "--checkpoint",
            str(model),
            "--sizes",
            "6",
            "--trials",
            "1",
        ]
    )
    with (output / "results.csv").open() as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 3 * len(METHODS)
    assert not any(r["error"] for r in rows)
    assert len((output / "traces.jsonl").read_text().splitlines()) == 12
    dst = tmp_path / "out.json"
    trace = tmp_path / "trace.json"
    main(
        [
            "place",
            str(src),
            str(dst),
            "--algorithm",
            "gasa",
            "--seed",
            "71",
            "--trace",
            str(trace),
            "--checkpoint",
            str(model),
        ]
    )
    validate(Circuit.load(dst))
    assert json.loads(trace.read_text())[-1]["best"] == pytest.approx(
        float(rows[len(METHODS) - 1]["score"])
    )


def test_checkpoint_and_scaling(tmp_path):
    torch = pytest.importorskip("torch")
    from siliconmind.gasa import load_guide
    from siliconmind.sage import FEATURES, GraphSAGE

    model = GraphSAGE()
    with torch.no_grad():
        model.head.weight.zero_()
        model.head.bias.copy_(torch.tensor([0.25, -0.5]))
    path = tmp_path / "sage.json"
    path.write_text(
        json.dumps(
            {
                "task": "greedy-displacement-v1",
                "features": FEATURES,
                "weights": {k: v.tolist() for k, v in model.state_dict().items()},
            }
        )
    )
    c = place(generate(7, "random", 1), 42)
    targets = load_guide(path)(c)
    for m in c.macros:
        assert targets[m.name] == (m.x + c.width / 4, m.y - c.height / 2)
