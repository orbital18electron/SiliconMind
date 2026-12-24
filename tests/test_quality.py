import json
from dataclasses import replace
from random import Random

import pytest

from siliconmind.cli import main
from siliconmind.generate import generate
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.moves import Ranked, candidates, preview, ranked
from siliconmind.objective import Grid, score
from siliconmind.placement import place, validate


def test_no_space():
    m = Macro("u", 4, 3, 0, 0)
    assert candidates(Circuit(4, 3, (m,), ()), {"u": m}, m, Random(1)) == ([], 16)


def test_trial_grid_and_choice():
    c = Circuit(
        12,
        12,
        (Macro("a", 2, 2, 1, 2), Macro("b", 2, 2, 4, 4), Macro("c", 1, 1, 8, 8)),
        (Net((Pin("a", 0, 0), Pin("b", 1, 1), Pin("c", 0, 0)), 2),),
    )
    grid = Grid(c)
    ref = grid.metrics()
    assert ref.hpwl == 26
    layout = {m.name: m for m in c.macros}
    m = c.macros[0]
    choices, _ = candidates(c, layout, m, Random(7))
    assert len(set(choices)) == 4 and m not in choices
    scores = []
    for b in choices:
        other = replace(c, macros=(b, *c.macros[1:]))
        validate(other)
        scores.append(score(Grid(other).metrics(), ref))
        assert preview(grid, layout, [0], b, ref) == pytest.approx(scores[-1])
    controller = Ranked(Random(1), Random(7), True, {}, method="exact")
    assert (
        controller.choose(m, c, layout, grid, [0], ref)
        == choices[scores.index(min(scores))]
    )
    assert score(controller.exact_grid.metrics(), ref) == pytest.approx(min(scores))
    assert grid.metrics() == ref and layout["a"] == m
    neural = Ranked(
        Random(1),
        Random(7),
        True,
        {},
        method="gasa-063",
        predict=lambda name, rows: [2, -1, -4, 5],
    )
    assert neural.choose(m, c, layout, grid, [0], ref) == choices[2]


@pytest.mark.parametrize("method", ["first", "exact"])
def test_direct_search(method):
    c = generate(15, "hierarchical", 12)
    start = place(c, 19)
    result, ctrl = ranked(c, 19, method=method, steps_per_macro=12)
    validate(result)
    assert result.nets == c.nets
    assert ctrl.guided == ctrl.guided_legal > 0
    assert ctrl.history[-1]["best"] == pytest.approx(
        score(Grid(result).metrics(), Grid(start).metrics())
    )
    assert result == ranked(c, 19, method=method, steps_per_macro=12)[0]


def test_quality_pipeline(tmp_path):
    pytest.importorskip("torch")
    from siliconmind.dataset import build_dataset
    from siliconmind.quality import load_quality, pack, predictor, sample

    root = tmp_path / "dataset"
    build_dataset(root, (7,), 10, methods=("random", "multi"))
    for tag, options in (("graph", []), ("local", ["--local"])):
        main(
            ["train-quality", str(root), str(tmp_path / tag), "--epochs", "2", *options]
        )
    path = tmp_path / "graph" / "quality.json"
    model = load_quality(path)
    with pytest.raises(ValueError, match="Incompatible"):
        load_quality(path, local=True)
    c = place(generate(9, "random", 16), 22)
    groups = sample(c, Grid(c).metrics(), Random(4), 2)
    args, y, n = pack([(c, groups)])
    assert y.shape == (2, 4)
    predicted = predictor(model, c)(c.macros[groups[0].cell].name, groups[0].inputs)
    assert predicted == pytest.approx((model(*args) / n)[0].tolist(), abs=1e-6)
    source = tmp_path / "example.json"
    c.save(source)
    output = tmp_path / "placed.json"
    trace = tmp_path / "trace.json"
    main(
        [
            "place",
            str(source),
            str(output),
            "--algorithm",
            "gasa-063",
            "--seed",
            "10",
            "--checkpoint",
            str(path),
            "--trace",
            str(trace),
        ]
    )
    validate(Circuit.load(output))
    history = json.loads(trace.read_text())
    assert history[-1]["refreshes"] == 4
    assert history[-1]["alternatives"] >= history[-1]["guided"] > 0
    main(
        ["train-sage", str(root), str(tmp_path / "old"), "--ensemble", "--epochs", "1"]
    )
    main(
        [
            "benchmark-063",
            str(tmp_path / "study"),
            "--ensemble",
            str(tmp_path / "old" / "ensemble.json"),
            "--quality",
            str(path),
            "--local",
            str(tmp_path / "local" / "quality.json"),
            "--sizes",
            "6",
            "--trials",
            "1",
            "--starts",
            "1",
        ]
    )
    summary = json.loads((tmp_path / "study" / "summary.json").read_text())
    assert len(summary["synthetic"]["effects"]) == 7
