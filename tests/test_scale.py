import json

import pytest

from siliconmind import scale
from siliconmind.cli import main


def study(seconds):
    cfg = dict.fromkeys(scale.MATCH, "same")
    cfg.update(
        seconds=seconds,
        stage="post_global_repair",
        labels={k: k for k in scale.METHODS},
        seeds=[72, 73],
        designs={"example": "hash"},
    )
    rows = [
        {
            "design": "example",
            "method": method,
            "seed": seed,
            "elapsed_s": seconds,
            "attempts": 10,
            "setup_ns": (seed - 73) * 0.5 + seconds / 8,
            "hold_ns": 0.01,
            "overflow": int(seed == 72),
            "wire_um": 12,
        }
        for method in scale.METHODS
        for seed in cfg["seeds"]
    ]
    return {"settings": cfg, "rows": rows}


@pytest.mark.parametrize(
    "values", [[1], [1, 1], [1, 0], [2, -1], [1, float("nan")], [1, float("inf")]]
)
def test_budget_validation(values):
    with pytest.raises(ValueError, match="distinct"):
        scale.budgets(values)


def test_matched_cli(tmp_path, monkeypatch):
    def fake(output, seconds, **kwargs):
        assert kwargs["seeds"] == [72, 73, 74]
        assert kwargs["trajectories"].name == "v096-training"
        assert kwargs["training"].name == "v093-training"
        assert kwargs["moves"].name == "v094-training"
        output.mkdir()
        (output / "summary.json").write_text(json.dumps(study(seconds)))

    monkeypatch.setattr(scale.directed, "benchmark", fake)
    dst = tmp_path / "experiment"
    main(
        [
            "benchmark-097",
            str(dst),
            "--seconds",
            "4",
            "1",
            "--design",
            "example",
            "chip.json",
        ]
    )
    data = json.loads((dst / "summary.json").read_text())
    assert data["seconds"] == [1, 4]
    assert data["comparison"][0]["setup_ps"] == -125
    final = data["comparison"][-1]
    assert final["closed"] == 1
    assert final["gain_vs_shortest"] == {
        "mean_ps": 375,
        "wins": 2,
        "n": 2,
        "interval_ps": [375, 375],
    }
    assert len((dst / "results.csv").read_text().splitlines()) == 21
    main(["report-097", str(dst)])


def test_reject_unmatched():
    for key in ("model_hashes", "platform", "designs", "flow"):
        other = study(2)
        other["settings"][key] = "changed"
        with pytest.raises(ValueError, match="differ"):
            scale.combine([study(1), other])
    for change in [
        {"elapsed_s": 2.05},
        {"error": "failed"},
        {"seed": 73},
        {"attempts": 0},
    ]:
        other = study(2)
        other["rows"][0].update(change)
        with pytest.raises(ValueError, match="block"):
            scale.combine([study(1), other])
