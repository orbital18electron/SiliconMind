from dataclasses import replace

import pytest

from siliconmind.cli import main
from siliconmind.generate import MODES, generate
from siliconmind.model import Circuit, Macro, Net, Pin
from siliconmind.placement import hpwl, place, validate

a = Macro("a", 4, 4, 0, 0)
b = Macro("b", 4, 4, 4, 0)
c = Macro("c", 4, 4, 0, 4)
pins = (Pin("a", 1, 1), Pin("b", 3, 0), Pin("c", 2, 2))
design = Circuit(8, 8, (a, b, c), (Net(pins, 2), Net(pins[:2], 0.5)))


def test_weighted_hyperedges():
    # Absolute pins (1,1), (7,0), (2,6).
    assert hpwl(design) == 2 * (6 + 6) + 0.5 * (6 + 1)
    validate(design)


@pytest.mark.parametrize(
    "x,y", [(3, 0), (1, 1), (-1, 0), (5, 0), (4, 5), (4, -1), (None, None)]
)
def test_illegal(x, y):
    with pytest.raises(ValueError):
        validate(replace(design, macros=(a, replace(b, x=x, y=y), c)))


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("n", [2, 5, 24, 100])
def test_reproducible(mode, n, tmp_path):
    original = generate(n, mode, 7)
    assert generate(n, mode, 7) == original
    placed = place(original, 42)
    validate(placed)
    assert placed == place(original, 42)
    assert placed.nets == original.nets
    assert original.macros[0].x is None
    path = tmp_path / "placed.json"
    placed.save(path)
    assert Circuit.load(path) == placed


@pytest.mark.parametrize("weight", [0, -1, float("nan"), float("inf"), True])
def test_bad_weights(weight):
    with pytest.raises(ValueError):
        Net(pins, weight)


@pytest.mark.parametrize("pin", [Pin("z", 0, 0), Pin("b", 5, 0), Pin("b", 0, -1)])
def test_bad_pin(pin):
    with pytest.raises(ValueError):
        replace(design, nets=(Net((pins[0], pin)),))


def test_invalid_models():
    for changes in ({"width": 0}, {"macros": (a, a)}, {"macros": ()}):
        with pytest.raises(ValueError):
            replace(design, **changes)
    with pytest.raises(ValueError):
        Net((pins[0], pins[0]))
    with pytest.raises(ValueError):
        replace(a, x=None)
    with pytest.raises(ValueError):
        generate(1, "random", 0)


@pytest.mark.parametrize("w,h", [(3, 20), (6, 6)])
def test_infeasible(w, h):
    with pytest.raises(ValueError, match="Infeasible"):
        place(replace(design, width=w, height=h), 0)


def test_exhausted():
    with pytest.raises(ValueError, match="exhausted"):
        place(Circuit(6, 6, (a, b), ()), 0, 10)


def test_cli(tmp_path, capsys):
    src, out, png = [
        str(tmp_path / name) for name in ("input.json", "out.json", "plot.png")
    ]
    main(["generate", src, "--seed", "7"])
    with pytest.raises(SystemExit):
        main(["check", src])
    main(["place", src, out, "--seed", "42"])
    main(["check", out])
    main(["plot", out, png])
    assert capsys.readouterr().out.count("Legal placement") == 3
    assert (tmp_path / "plot.png").read_bytes().startswith(b"\x89PNG")


def test_malformed(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="Malformed"):
        Circuit.load(path)
