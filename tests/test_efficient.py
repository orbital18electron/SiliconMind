import json
from dataclasses import replace
from random import Random

import pytest

from siliconmind.cli import main
from siliconmind.efficient import Efficient, SpatialIndex, efficient
from siliconmind.generate import generate
from siliconmind.model import Circuit, Macro
from siliconmind.moves import candidates
from siliconmind.objective import Grid, score
from siliconmind.placement import place, validate


def test_index_spanning_edges_and_commit():
    a = Macro("a", 6, 3, 0, 0)
    b = Macro("b", 3, 3, 6, 0)
    c = Circuit(9, 7, (a, b, Macro("c", 1, 1, 0, 6), Macro("d", 1, 1, 8, 6)), ())
    index = SpatialIndex(c)
    assert not index.blocked(a, {"a"})
    assert index.blocked(Macro("probe", 1, 1, 5, 2), {})
    assert not index.blocked(Macro("probe", 2, 1, 5, 3), {})
    assert not index.blocked(Macro("probe", 2, 1, 5, 2), {"a", "b"})
    dest = replace(a, x=2, y=3)
    index.commit({"a": a}, {"a": dest})
    assert not index.blocked(Macro("probe", 1, 1, 5, 2), {})
    assert index.blocked(Macro("probe", 1, 1, 7, 5), {})


@pytest.mark.parametrize("size", [7, 24, 64])
def test_index_matches_full_scan(size):
    c = place(generate(size, "hierarchical", 6400), 17)
    layout = {m.name: m for m in c.macros}
    index = SpatialIndex(c)
    for i, m in enumerate(c.macros):
        assert index.sample(c, m, Random(i), 4) == candidates(c, layout, m, Random(i))


def test_revalidate_queue():
    m = Macro("m", 1, 1, 0, 0)
    b = Macro("b", 1, 1, 1, 0)
    c = Circuit(3, 1, (m, b), ())
    ctrl = Efficient(Random(1), Random(2), True, {}, selective=False)
    good = replace(m, x=2)
    blocked = replace(m, x=1)
    ctrl.pending.extend(
        [(0, m, [good]), (39, good, [blocked]), (40, m, [blocked, good])]
    )
    assert (
        ctrl.choose(m, c, {"m": m, "b": b}, None, None, SpatialIndex(c), 41, 0.2)
        == good
    )
    assert ctrl.stale == 2 and ctrl.guided == 1
    assert ctrl.policy(0, 10, 0.1)[1] == 3
    assert ctrl.policy(10, 10, 0.5)[1] == 2
    assert ctrl.policy(20, 10, 0.5)[1] == 4


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_indexed_sa_rollback(seed):
    c = generate(22, "random", seed)
    result, ctrl = efficient(c, seed, None)
    validate(result)
    ref = Grid(place(c, seed)).metrics()
    assert ctrl.history[-1]["best"] == pytest.approx(score(Grid(result).metrics(), ref))
    assert ctrl.refreshes == ctrl.guided == 0
    assert efficient(c, seed, None)[0] == result


def test_batch_and_solver(tmp_path):
    torch = pytest.importorskip("torch")
    from siliconmind.objective import DEFAULT
    from siliconmind.quality import TASK, Quality, batch_predictor, predictor
    from siliconmind.sage import FEATURES

    torch.manual_seed(41)
    torch.set_num_threads(1)
    model = Quality().eval()
    c = generate(16, "random", 64)
    initial = place(c, 4)
    groups = [
        (m.name, [[float(i) / 10] * 14 for i in range(n)])
        for m, n in zip(initial.macros[:3], (2, 4, 3), strict=True)
    ]
    old = predictor(model, initial)
    new = batch_predictor(model, initial)
    for group, values in zip(groups, new(groups), strict=True):
        assert values == pytest.approx(old(*group), abs=1e-7)
    result, ctrl = efficient(c, 4, model)
    validate(result)
    assert ctrl.history[-1]["best"] == pytest.approx(
        score(Grid(result).metrics(), Grid(initial).metrics())
    )
    assert ctrl.refreshes == 4 and ctrl.batches > 0 and ctrl.skipped > 0
    assert result == efficient(c, 4, model)[0]
    assert result.nets == c.nets
    checkpoint = tmp_path / "model.json"
    checkpoint.write_text(
        json.dumps(
            {
                "task": TASK,
                "local": False,
                "features": FEATURES,
                "objective": DEFAULT,
                "weights": {k: v.tolist() for k, v in model.state_dict().items()},
            }
        )
    )
    source = tmp_path / "input.json"
    c.save(source)
    main(
        [
            "place",
            str(source),
            str(tmp_path / "placed.json"),
            "--seed",
            "4",
            "--algorithm",
            "gasa-064",
            "--checkpoint",
            str(checkpoint),
        ]
    )
    assert Circuit.load(tmp_path / "placed.json") == result
    main(
        [
            "benchmark-064",
            str(tmp_path / "out"),
            "--quality",
            str(checkpoint),
            "--trials",
            "1",
            "--starts",
            "1",
            "--sizes",
            "6",
        ]
    )
    report = json.loads((tmp_path / "out" / "summary.json").read_text())
    assert len(report["synthetic"]["effects"]) == 10
    assert report["synthetic"]["effects"]["gasa-063"]["pairs"] == 3
