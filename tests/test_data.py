import json

import pytest

from siliconmind.cli import main
from siliconmind.dataset import build_dataset, verify_dataset
from siliconmind.model import Circuit
from siliconmind.netlist import parse_yosys, read_sizes


@pytest.fixture
def files(tmp_path):
    src = tmp_path / "design.json"
    lef = tmp_path / "library.lef"
    lef.write_text("MACRO Gate\n  SIZE 0.75 BY 1.4 ; # example\nEND Gate\n")
    cells = {
        name: {"type": "Gate", "connections": {"A": bits}}
        for name, bits in [
            ("a", [2, 3, 2, "0"]),
            ("b", [2, 3, 4, "x"]),
            ("c", [2, "z", "1"]),
        ]
    }
    src.write_text(
        json.dumps(
            {"modules": {"top": {"cells": cells, "ports": {"in": {"bits": [4]}}}}}
        )
    )
    return src, lef


def test_bit_incidence(files):
    c, r = parse_yosys(*files, "top")
    assert [(p.macro, p.dx, p.dy) for p in c.nets[0].pins] == [
        (n, 375, 700) for n in "abc"
    ]
    assert [p.macro for p in c.nets[1].pins] == ["a", "b"]
    assert r["signal_bit_ids"] == [2, 3]
    assert r["constant_connections"] == 4
    assert (
        r["single_cell_bits"]
        == r["collapsed_cell_bit_repeats"]
        == r["excluded_top_ports"]
        == 1
    )
    assert r["actual_utilization"] <= 0.22


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "MACRO Gate\nEND Gate",
        "MACRO Gate\nSIZE 1 BY 2 ;",
        "MACRO Gate\nSIZE -1 BY 2;\nEND Gate",
        "MACRO Gate\nSIZE 0.0001 BY 2;\nEND Gate",
        "MACRO Gate\nSIZE 1 BY 1;\nEND Gate\n" * 2,
    ],
)
def test_lef_errors(files, bad):
    files[1].write_text(bad)
    with pytest.raises(ValueError):
        read_sizes(files[1])


@pytest.mark.parametrize("bad", [True, -1, 3.4, "22", None, {}])
def test_bad_bit(files, bad):
    src, lef = files
    d = json.loads(src.read_text())
    d["modules"]["top"]["cells"]["a"]["connections"]["A"] = [bad]
    src.write_text(json.dumps(d))
    with pytest.raises(ValueError, match="Invalid bit"):
        parse_yosys(src, lef, "top")


def test_missing_top_and_cell(files):
    with pytest.raises(ValueError, match="top"):
        parse_yosys(*files, "unknown")
    with pytest.raises(ValueError, match="Utilization"):
        parse_yosys(*files, "top", 0)
    files[1].write_text(files[1].read_text().replace("Gate", "Other"))
    with pytest.raises(ValueError, match="missing LEF"):
        parse_yosys(*files, "top")


def test_end_to_end(files, tmp_path):
    src, lef = files
    imp = tmp_path / "import"
    root = tmp_path / "data"
    main(["import-yosys", str(src), str(imp), "--top", "top", "--lef", str(lef)])
    main(["dataset", str(root), "--imports", str(imp), "--count", "0"])
    main(["verify-dataset", str(root)])
    row = json.loads((root / "manifest.jsonl").read_text())
    assert row["split"] == "test"
    assert len(row["labels"]) == 5
    assert (
        Circuit.load(root / row["id"] / "multi.json").nets
        == Circuit.load(imp / "circuit.json").nets
    )
    with pytest.raises(ValueError, match="Duplicate"):
        build_dataset(tmp_path / "repeat", count=0, imports=(imp, imp))
    assert not (tmp_path / "repeat").exists()
    (imp / "circuit.json").write_text("{}")
    with pytest.raises(ValueError, match="report"):
        build_dataset(tmp_path / "repeat", count=0, imports=(imp,))


def test_stable_splits(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in [a, b]:
        build_dataset(root, (8,), 10, methods=("random",))
        verify_dataset(root)
    assert (a / "manifest.jsonl").read_bytes() == (b / "manifest.jsonl").read_bytes()
    assert json.loads((a / "summary.json").read_text())["splits"] == {
        "train": 24,
        "validation": 3,
        "test": 3,
    }
    with pytest.raises(ValueError, match="new dataset"):
        build_dataset(a)
    path = a / "manifest.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["labels"][0]["hpwl"] += 1
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(ValueError, match="Label mismatch"):
        verify_dataset(a)
    (b / "random-8-7" / "random.json").write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        verify_dataset(b)


def test_failure(tmp_path, monkeypatch):
    def fail(*args):
        raise ValueError("infeasible")

    monkeypatch.setattr("siliconmind.dataset.solve", fail)
    path = tmp_path / "failed"
    build_dataset(path, (8,), 1, methods=("random",))
    verify_dataset(path)
    assert json.loads((path / "summary.json").read_text())["failed"] == 3
