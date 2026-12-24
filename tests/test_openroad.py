import pytest

from siliconmind.model import Circuit, Macro
from siliconmind.openroad import emit, measure, routing_view, verilog

C = Circuit(8000, 8000, (Macro("$foo", 380, 1400, 190, 0),), ())


def test_export(tmp_path):
    cell = {"type": "DFF_X1", "connections": {"CK": [2], "D": [3], "Q": [4]}}
    m = {
        "ports": {
            "clk": {"direction": "input", "bits": [2]},
            "d": {"direction": "input", "bits": [3]},
            "q": {"direction": "output", "bits": [4]},
        },
        "cells": {"$foo": cell},
    }
    emit(tmp_path, m, C, 1.25)
    assert "DFF_X1 u0 (.CK(p2), .D(p3), .Q(p4));" in (tmp_path / "chip.v").read_text()
    assert (tmp_path / "origins.txt").read_text() == "u0 4180 5600\n"
    assert (
        "1.25 -name core [get_ports p2]" in (tmp_path / "constraints.sdc").read_text()
    )
    assert (tmp_path / "pins.tcl").read_text().count("place_pin ") == 3
    cell["type"] = "bad;name"
    with pytest.raises(ValueError):
        verilog(m, C)
    cell["type"] = "DFF_X1"
    cell["connections"]["D"] = ["0"]
    with pytest.raises(ValueError):
        verilog(m, C)


def test_def(tmp_path):
    path = tmp_path / "routed.def"
    path.write_text("""UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 200 300 ) ;
NETS 2 ;
 - clk ( PIN clk ) + USE CLOCK
 + ROUTED metal4 ( 1 2 ) ( * 7 ) ;
 - d ( PIN d ) + USE SIGNAL
 + ROUTED metal2 TAPER ( 3 4 0 ) ( 9 * 0 ) ;
END NETS
""")
    view = routing_view(path)
    assert view["clock"] == {"4": [[1, 2, 1, 7]]}
    assert view["signal"] == {"2": [[3, 4, 9, 4]]}


def test_measure(tmp_path):
    log = tmp_path / "openroad.log"
    log.write_text("")
    with pytest.raises(ValueError, match="Incomplete"):
        measure(tmp_path)
    for f in ["setup.rpt", "hold.rpt", "routed.spef"]:
        (tmp_path / f).write_text("Startpoint: p2")
    log.write_text("""metal2 1.25um 50%
metal3 1.25um 50%
Total number of vias = 5
Number of violations = 3
Number of violations = 0
Extract 2 nets
Found 1 unannotated drivers.
 u0/QN
Found 0 partially unannotated drivers.
worst slack max 0.125
tns max 0.0
worst slack min -0.01
tns min -0.02
SM_COMPLETE
""")
    path = tmp_path / "routed.def"
    path.write_text("\nNETS 1 ; - n1 ( u0 QN ) ; END NETS")
    r = measure(tmp_path)
    assert (r["wire_um"], r["drc"], r["hold_ns"]) == (2.5, 0, -0.01)
    path.write_text("\nNETS 1 ; - n1 ( u0 QN ) ( u1 D ) ; END NETS")
    with pytest.raises(ValueError, match="connected"):
        measure(tmp_path)

    log.write_text(log.read_text().replace("u0/QN", "p10"))
    path.write_text("\nNETS 1 ; - p10 ( PIN p10 ) + USE SIGNAL ; END NETS")
    assert measure(tmp_path)["unannotated"] == 1
    path.write_text("\nNETS 1 ; - p10 ( PIN p10 ) ( u1 D ) + USE SIGNAL ; END NETS")
    with pytest.raises(ValueError, match="connected"):
        measure(tmp_path)
    path.write_text("\nNETS 1 ; - p1 ( PIN p1 ) + USE SIGNAL ; END NETS")
    with pytest.raises(ValueError, match="Missing unannotated port"):
        measure(tmp_path)


def test_routed_timing_path(tmp_path):
    path = tmp_path / "routed.def"
    path.write_text("""UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 100 200 ) ;
NETS 3 ;
 - clk ( PIN p2 ) ( u1 CK ) + USE CLOCK
 + ROUTED metal4 ( 2 4 ) ( * 10 ) ;
 - data ( u1 Q ) ( u2 D ) + USE SIGNAL
 + ROUTED metal3 ( 4 5 ) ( 7 * ) ;
 - input ( PIN p3 ) ( hold106 A ) + USE SIGNAL
 + ROUTED metal2 ( 7 9 ) ( * 13 ) ;
END NETS
""")
    (tmp_path / "setup.rpt").write_text(
        "^ u1/CK (DFF)\nv u1/Q (DFF)\ndata arrival time\n^ p3 (in)"
    )
    (tmp_path / "hold.rpt").write_text("^ p3 (in)\ndata arrival time")
    view = routing_view(path)
    assert view["setup"] == {"3": [[4, 5, 7, 5]]}
    assert view["hold"] == {"2": [[7, 9, 7, 13]]}
