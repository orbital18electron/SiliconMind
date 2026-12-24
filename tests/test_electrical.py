import json
from pathlib import Path

import pytest

from siliconmind.closure import detail, run_phase
from siliconmind.model import Circuit, Macro, Net, Pin


def test_table_and_limits(tmp_path):
    pytest.importorskip("torch")
    from siliconmind.electrical import interpolate, tables

    path = tmp_path / "tiny.lib"
    path.write_text("""cell (G_X1) {
 pin (Z) {
  timing () {
    related_pin : "A";
    cell_fall(Timing_7_7) {
      index_1 ("0,0.1"); index_2 ("1,5"); values ("1,2","3,4");
    }
  }
 }
}
""")
    lut = tables(path)["G_X1", "A", "Z"][0]
    assert interpolate(*lut, 0.05, 3) == pytest.approx(2.5)
    assert interpolate(*lut, 1, -3) == 3
    assert interpolate(*lut, 0.025, 5) == pytest.approx(2.5)
    path.write_text(path.read_text().replace("index_2", "missing"))
    with pytest.raises(ValueError, match="index_2"):
        tables(path)


def test_weighted_messages():
    torch = pytest.importorskip("torch")
    from siliconmind.electrical import aggregate

    x = torch.tensor([[1.0], [5.0], [0.0]])
    out = aggregate(
        x,
        torch.tensor([0, 1]),
        torch.tensor([2, 2]),
        torch.tensor([[3.0, 0.2], [1.0, 0.4]]),
    )
    assert out[2, 0].item() == 2
    assert out[2, 2].item() == pytest.approx(2.5)
    assert out[0].tolist() == [0.0, 0.0, 0.0]


def test_ports_arcs_and_output_load():
    pytest.importorskip("torch")
    from siliconmind.electrical import graph

    lib = {"G": {"A": ("input", 2.0, 0.0), "Z": ("output", 4.0, 0.02)}}
    c = Circuit(
        10000,
        10000,
        (Macro("a", 100, 100), Macro("b", 100, 100)),
        (Net((Pin("a", 0, 0), Pin("b", 0, 0))),),
    )
    source = """input p2;
output p5;
G u0 (.A(p2), .Z(n3));
G u1 (.A(n3), .Z(p5));
"""
    coords = """place_pin -pin_name p2 -layer metal5 -location {0.070 1.100}
place_pin -pin_name p5 -layer metal5 -location {13.700 1.100}"""
    arcs = {("G", "A", "Z"): [((0.0, 0.1), (1.0, 5.0), (1.0, 2.0, 3.0, 4.0))]}
    _, ports, edges, weights, names = graph(c, source, coords, lib, arcs)
    assert names == ["p2", "p5"]
    assert ports[:, 10:].tolist() == [[1.0, 0.0], [0.0, 1.0]]
    wire = dict(zip(map(tuple, edges.T.tolist()), weights.tolist(), strict=True))
    assert wire[(2, 0)] == pytest.approx([2.0, 2.25])
    assert wire[(0, 1)] == pytest.approx([2.0, 3.0])
    assert wire[(1, 3)] == [5.0, 0.0]


def test_before_after_measurement(tmp_path, monkeypatch):
    def fake(*args, cwd, stdout, **kwargs):
        stdout.write("""SM_BEFORE
worst slack max -0.2
worst slack min -0.1
SM_REPAIR
Total  10  1  10.00%  0 /  0 /  0
metal2  3.00um  100%
worst slack max 0.02
worst slack min 0.01
tns max 0.0
tns min 0.0
SM_COMPLETE
""")
        for name in ("setup", "hold"):
            (cwd / (name + ".rpt")).write_text("Startpoint: p3")

    monkeypatch.setattr("siliconmind.closure.subprocess.run", fake)
    r = run_phase(tmp_path, Path("fake"), tmp_path)
    assert (r["before_setup_ns"], r["before_hold_ns"], r["setup_ns"], r["hold_ns"]) == (
        -0.2,
        -0.1,
        0.02,
        0.01,
    )


def test_detail_rejects_other_protocol(tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({"settings": {}}))
    with pytest.raises(ValueError, match="Mismatched"):
        detail(tmp_path, [("d", "47")], Path("fake"), tmp_path, 1)
