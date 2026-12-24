import json

import pytest

from siliconmind import selection
from siliconmind.cli import main


def cases():
    seeds = [75, 76, 77, 78, 79]
    budgets = [1.5, 4.5]
    designs = {"a": "first", "b": "second"}
    rows = []
    detail = []
    for d in designs:
        for s in seeds:
            for m in selection.METHODS:
                v = 0.125 if m == "rank-sage" else 0.0
                row = {
                    "method": m,
                    "design": d,
                    "seed": s,
                    "folder": f"{d}-{s}-{m}",
                    "setup_ns": v,
                    "hold_ns": 0.0,
                    "overflow": 0,
                }
                rows.extend(dict(row, budget_s=t) for t in budgets)
                if s == 75:
                    detail.append(
                        dict(
                            row,
                            global_setup_ns=v,
                            global_hold_ns=0.0,
                            drc=0,
                            extracted=10,
                        )
                    )
    return {
        "budgets": [{"designs": designs, "seeds": seeds}],
        "seconds": budgets,
        "rows": rows,
    }, detail


def test_selection_hand_computed():
    data, detail = cases()
    result = selection.decide(data, detail)
    assert result["default"] == "rank-sage"
    assert result["eligible"] == ["rank-sage"]
    first = result["candidates"]["rank-sage"][0]
    assert first["gain_ps"] == 125
    assert first["interval_ps"] == [125, 125]
    assert first["metrics"]["closed"] == 10
    assert result["candidates"]["repair-hybrid"][0]["tests"]["interval"] is False


@pytest.mark.parametrize(
    "metric,value", [("drc", 1), ("hold_ns", -0.001), ("setup_ns", -0.5)]
)
def test_extraction_can_veto(metric, value):
    data, detail = cases()
    next(r for r in detail if r["method"] == "rank-sage")[metric] = value
    assert selection.decide(data, detail)["default"] == "timing-sa"


def test_unmatched_extraction_and_majority():
    data, detail = cases()
    with pytest.raises(ValueError, match="complete"):
        selection.decide(data, detail[:-1])
    with pytest.raises(ValueError, match="Mismatched"):
        selection.decide(data, [dict(detail[0], global_hold_ns=1), *detail[1:]])
    for r in data["rows"]:
        if r["method"] == "rank-sage" and r["design"] == "a" and r["budget_s"] == 1.5:
            r["setup_ns"] = 0.0
    result = selection.decide(data, detail)
    assert result["default"] == "timing-sa"
    assert result["candidates"]["rank-sage"][0]["tests"]["majority"] is False


def test_split_and_cli(tmp_path, monkeypatch):
    prior = {"training_designs": {"old": "a"}, "designs": {"other": "b"}, "seeds": [72]}
    for d in [
        {"old": "c"},
        {"other": "c"},
        {"alias": "a"},
        {"alias": "b"},
        {"alias": "d"},
    ]:
        with pytest.raises(ValueError, match="overlaps|distinct"):
            selection.check_split({**d, "fresh": "d"}, range(75, 80), prior)
    with pytest.raises(ValueError, match="fresh"):
        selection.check_split({"a": "c", "b": "d"}, range(72, 77), prior)
    settings = {}
    monkeypatch.setattr(
        selection, "benchmark", lambda **kwargs: settings.update(kwargs)
    )
    main(
        [
            "benchmark-098",
            str(tmp_path),
            "--design",
            "a",
            "a.json",
            "--design",
            "b",
            "b.json",
        ]
    )
    assert settings["seeds"] == list(range(75, 80))
    assert settings["seconds"] == [1.5, 4.5]
    assert settings["training"].name == "v093-training"
    assert settings["moves"].name == "v094-training"
    assert settings["prior"].name == "v097"
    monkeypatch.setattr(
        selection, "place_timing", lambda **kwargs: settings.update(kwargs)
    )
    main(["place-timing", "mapped.json", "output", "--top", "a", "--seed", "1"])
    assert settings["algorithm"] == "timing-sa"


def test_report_refuses_mismatched_models(tmp_path, monkeypatch):
    data, _ = cases()
    prior = tmp_path / "prior"
    prior.mkdir()
    cfg = data["budgets"][0]
    for k in (
        "flow",
        "closure",
        "training",
        "platform",
        "version",
        "clock_ns",
        "setup_margin_ns",
        "hold_guard_ns",
    ):
        cfg[k] = "fixed"
    cfg["model_hashes"] = {"repair": "a", "rank": "b", "residual": "c"}
    old = dict(
        cfg, designs={"held": "z"}, training_designs={}, seeds=[74], model_hashes={}
    )
    (prior / "summary.json").write_text(json.dumps({"budgets": [old]}))
    monkeypatch.setattr(selection.scale, "read_studies", lambda *args: data)
    with pytest.raises(ValueError, match="Models"):
        selection.report(tmp_path, prior)
