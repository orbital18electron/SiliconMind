"""Integer die coordinates, with each pin relative to its macro's lower left."""

import json
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path


def dimensions(width: int, height: int) -> None:
    if any(type(v) is not int or v <= 0 for v in (width, height)):
        raise ValueError("Dimensions must be positive integers")


@dataclass(frozen=True)
class Macro:
    name: str
    width: int
    height: int
    x: int | None = None
    y: int | None = None

    def __post_init__(self) -> None:
        dimensions(self.width, self.height)
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Expected a macro name")
        if (self.x, self.y) != (None, None) and any(
            type(v) is not int for v in (self.x, self.y)
        ):
            raise ValueError("Supply both integer coordinates or neither")

    @property
    def origin(self) -> tuple[int, int]:
        if self.x is None or self.y is None:
            raise ValueError(f"{self.name} is unplaced")
        return self.x, self.y


@dataclass(frozen=True)
class Pin:
    macro: str
    dx: int
    dy: int


@dataclass(frozen=True)
class Net:
    pins: tuple[Pin, ...]
    weight: float = 1.0

    def __post_init__(self) -> None:
        if len(set(self.pins)) < 2 or len(set(self.pins)) != len(self.pins):
            raise ValueError(
                "Each net requires at least two distinct pins without duplicates"
            )
        if (
            type(self.weight) not in (float, int)
            or not isfinite(self.weight)
            or self.weight <= 0
        ):
            raise ValueError("Invalid net weight")


@dataclass(frozen=True)
class Circuit:
    width: int
    height: int
    macros: tuple[Macro, ...]
    nets: tuple[Net, ...]

    def __post_init__(self) -> None:
        dimensions(self.width, self.height)
        index = {m.name: m for m in self.macros}
        if not index or len(index) != len(self.macros):
            raise ValueError("Provide uniquely named macros")
        for net in self.nets:
            for p in net.pins:
                m = index.get(p.macro)
                if (
                    m is None
                    or type(p.dx) is not int
                    or type(p.dy) is not int
                    or not (0 <= p.dx <= m.width and 0 <= p.dy <= m.height)
                ):
                    raise ValueError(f"Invalid pin {p}")

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf8")

    @classmethod
    def load(cls, path: Path) -> "Circuit":
        return cls.from_dict(json.loads(path.read_text(encoding="utf8")))

    @classmethod
    def from_dict(cls, source: dict) -> "Circuit":
        """Read the same hypergraph schema from a placement or saved run."""
        if not isinstance(source, dict):
            raise ValueError("Expected a circuit object")  # noqa: TRY004 - same malformed-input contract as load
        data = source.copy()
        try:
            macros = tuple(Macro(**m) for m in data.pop("macros"))
            nets = []
            for n in data.pop("nets"):
                n = dict(n)
                pins = tuple(Pin(**p) for p in n.pop("pins"))
                nets.append(Net(pins, **n))
            return cls(macros=macros, nets=tuple(nets), **data)
        except (TypeError, KeyError, AttributeError, OverflowError) as e:
            raise ValueError(f"Malformed circuit: {e}") from e
