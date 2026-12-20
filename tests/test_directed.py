from math import log1p

import pytest

from siliconmind.directed import METHODS, initial, statistics
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.openroad import global_metrics
from siliconmind.placement import validate


def fixture():
    return Circuit(
        100,
        100,
        tuple(Macro(n, 3, 2) for n in "abc"),
        (Net(tuple(Pin(n, 0, 0) for n in "abc")),),
    )


def test_local_seed():
    first = initial(fixture(), 32)
    validate(first)
    assert first == initial(fixture(), 32)
    assert first.nets == fixture().nets
    assert [m.name for m in first.macros] == list("abc")


def test_pairs():
    config = {"seeds": [1, 2], "designs": ["a", "b"]}
    rows = [
        {
            "design": d,
            "method": m,
            "seed": s,
            "setup_ns": float(s) + (0.02 if m == "directed" else 0),
            "directed_prediction_ns": 0,
            "symmetric_prediction_ns": 0,
        }
        for s in config["seeds"]
        for d in config["designs"]
        for m in METHODS
    ]
    result = statistics(config, rows)
    pair = next(r for r in result["pairs"] if r["method"] == "directed")
    assert pair["interval_ps"] == pytest.approx([20, 20])
    assert pair["wins"] == 4
    for bad in [rows[:-1], rows + rows[:1]]:
        with pytest.raises(ValueError):
            statistics(config, bad)


def test_liberty_and_direction(tmp_path):
    torch = pytest.importorskip("torch")
    from siliconmind.directed_sage import Directed, encode, library, topology

    f = tmp_path / "fixture.lib"
    f.write_text("""time_unit : "1ns";
capacitive_load_unit (1,ff);
cell (INV_X1) {
 pin (A) { direction : input; capacitance : 2; }
 pin (ZN) { direction : output; max_capacitance : 4;
 timing () { cell_rise(T) { values ("0.1,0.2,0.3"); } } }
}""")
    lib = library(f)
    assert lib["INV_X1"]["ZN"] == ("output", 4, 0.2)
    source = """INV_X1 u0 (.ZN(n3), .A(p2));
INV_X1 u1 (.A(n3), .ZN(p4));
INV_X1 u2 (.A(n3), .ZN(p5));
"""
    c = initial(fixture(), 88)
    features, edges = topology(source, c, lib)
    assert edges.tolist() == [[0, 0], [1, 2]]
    assert features[0].tolist() == pytest.approx(
        [0, log1p(2), log1p(4), 2, log1p(4), log1p(2)]
    )
    with pytest.raises(ValueError, match="Multiple drivers"):
        topology(source.replace("p4", "n3"), c, lib)
    x, _ = encode(c, (features, edges))
    torch.manual_seed(12)
    for directed in (True, False):
        model = Directed(directed)
        result, _ = model(x, edges, [3])
        reverse, _ = model(x, edges.flip(0), [3])
        assert torch.allclose(result, reverse) is not directed


def test_overflow_retained(tmp_path):
    for f in ["setup.rpt", "hold.rpt"]:
        (tmp_path / f).write_text("Startpoint: u0")
    log = tmp_path / "openroad.log"
    log.write_text("""Total  6000  3000  50.00%  1 /  2 /  11
metal3  5.00um  50%
metal4  5.00um  50%
worst slack max -0.3
tns max -0.5
worst slack min 0.02
tns min 0.0
SM_COMPLETE
""")
    result = global_metrics(tmp_path)
    assert result["overflow"] == 11 and result["wire_um"] == 10
    assert "drc" not in result
    log.write_text("partial")
    with pytest.raises(ValueError):
        global_metrics(tmp_path)


def test_clock_pins_do_not_receive_data_messages():
    pytest.importorskip("torch")
    from siliconmind.directed_sage import topology

    lib = {
        "DFF_X1": {"CK": ("input", 1, 0), "D": ("input", 2, 0), "Q": ("output", 4, 0.1)}
    }
    text = """DFF_X1 u0 (.CK(p2), .D(p3), .Q(n4));
DFF_X1 u1 (.CK(n4), .D(p5), .Q(p6));
DFF_X1 u2 (.CK(p2), .D(n4), .Q(p7));
"""
    _, edges = topology(text, fixture(), lib)
    assert edges.tolist() == [[0], [2]]
