"""Reproducible, circuit-level splits with placement labels."""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

from .classical import ALGORITHMS, solve
from .generate import MODES, generate
from .model import Circuit
from .netlist import digest
from .objective import DEFAULT, Grid, score
from .placement import validate


def _write(path: Path, record: dict) -> None:
    path.write_text(
        json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


def _split(index: int) -> str:
    return (("train",) * 8 + ("validation", "test"))[index % 10]


def _designs(
    sizes: tuple[int, ...], count: int, seed: int, imports: tuple[Path, ...]
) -> Iterator[tuple[str, str, Circuit, dict]]:
    for index, folder in enumerate(imports):
        path = folder / "circuit.json"
        report = json.loads((folder / "import.json").read_text(encoding="utf8"))
        if (
            not isinstance(report, dict)
            or report.get("format") != "yosys-lef"
            or report.get("circuit_sha256") != digest(path)
        ):
            raise ValueError(f"Import report does not match {path}")
        yield f"external-{index}", "test", Circuit.load(path), report
    for n in sizes:
        for i in range(count):
            # Keep the same geometry seed together across all connectivity modes.
            split = _split(i)
            for mode in MODES:
                yield (
                    f"{mode}-{n}-{seed + i}",
                    split,
                    generate(n, mode, seed + i),
                    {"format": "synthetic", "mode": mode, "seed": seed + i},
                )


def _labels(
    c: Circuit, folder: Path, seed: int, methods: tuple[str, ...]
) -> list[dict]:
    labels = []
    reference = None
    for method in methods:
        row = {"algorithm": method, "seed": seed}
        try:
            placed = solve(c, seed, method)
            validate(placed)
        except ValueError as exc:
            labels.append({**row, "error": str(exc)})
            continue
        metrics = Grid(placed).metrics()
        if method == "random":
            reference = metrics
        path = folder / f"{method}.json"
        placed.save(path)
        labels.append(
            {
                **row,
                **metrics._asdict(),
                "score": score(metrics, reference) if reference else None,
                "placement": path.name,
                "sha256": digest(path),
            }
        )
    return labels


def build_dataset(
    output: Path,
    sizes: tuple[int, ...] = (24, 64, 100),
    count: int = 10,
    seed: int = 7,
    placement_seed: int = 42,
    imports: tuple[Path, ...] = (),
    methods: tuple[str, ...] = ALGORITHMS,
) -> None:
    if output.exists():
        raise ValueError(f"Choose a new dataset directory: {output}")
    if (
        count < 0
        or (not imports and not count)
        or not sizes
        or min(sizes) < 2
        or len(set(sizes)) != len(sizes)
    ):
        raise ValueError("Expected unique sizes >=2 and positive count, or imports")
    if (
        not methods
        or methods[0] != "random"
        or len(set(methods)) != len(methods)
        or not set(methods) <= set(ALGORITHMS)
    ):
        raise ValueError("Choose distinct algorithms starting with random")
    output.parent.mkdir(parents=True, exist_ok=True)
    splits: Counter[str] = Counter()
    seen = set()
    legal = failed = 0
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "data"
        root.mkdir()
        with (root / "manifest.jsonl").open("w", encoding="utf8") as stream:
            for name, split, c, source in _designs(sizes, count, seed, imports):
                folder = root / name
                folder.mkdir()
                path = folder / "circuit.json"
                c.save(path)
                fingerprint = digest(path)
                if fingerprint in seen:
                    raise ValueError(f"Duplicate circuit {name}")
                seen.add(fingerprint)
                splits[split] += 1
                _write(folder / "source.json", source)
                labels = _labels(c, folder, placement_seed, methods)
                failed += sum("error" in row for row in labels)
                legal += sum("placement" in row for row in labels)
                record = {
                    "id": name,
                    "split": split,
                    "format": source["format"],
                    "macros": len(c.macros),
                    "nets": len(c.nets),
                    "circuit_sha256": fingerprint,
                    "labels": labels,
                }
                stream.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        summary = {
            "schema": 1,
            "version": "0.4.0",
            "sizes": sizes,
            "count": count,
            "seed": seed,
            "placement_seed": placement_seed,
            "methods": methods,
            "weights": DEFAULT,
            "splits": dict(splits),
            "legal": legal,
            "failed": failed,
        }
        _write(root / "summary.json", summary)
        root.rename(output)
    print(
        f"{len(seen)} circuits {dict(splits)} | {legal} legal placements | {failed} failures"
    )


def _verify_labels(folder: Path, c: Circuit, labels: list[dict], summary: dict) -> int:
    from dataclasses import replace
    from math import isclose

    if [r["algorithm"] for r in labels] != summary["methods"]:
        raise ValueError(f"Algorithm mismatch in {folder.name}")
    reference = None
    legal = 0
    for row in labels:
        method = row["algorithm"]
        if method not in ALGORITHMS or row["seed"] != summary["placement_seed"]:
            raise ValueError(f"Invalid label for {folder.name}")
        if "error" in row:
            if "placement" in row or not row["error"]:
                raise ValueError("Malformed failure label")
            continue
        path = folder / f"{method}.json"
        if row["placement"] != path.name or digest(path) != row["sha256"]:
            raise ValueError(f"Placement checksum mismatch: {path}")
        result = Circuit.load(path)
        validate(result)
        if (
            replace(
                result, macros=tuple(replace(m, x=None, y=None) for m in result.macros)
            )
            != c
        ):
            raise ValueError(f"Changed geometry or connectivity: {path}")
        values = Grid(result).metrics()
        if method == "random":
            reference = values
        expected = score(values, reference) if reference else None
        if (
            any(
                not isclose(row[key], v, abs_tol=1e-12)
                for key, v in values._asdict().items()
            )
            or row["score"] != expected
        ):
            raise ValueError(f"Label mismatch: {path}")
        legal += 1
    return legal


def verify_dataset(root: Path) -> None:
    summary = json.loads((root / "summary.json").read_text(encoding="utf8"))
    seen = set()
    splits: Counter[str] = Counter()
    legal = failed = 0
    try:
        if summary["schema"] != 1 or tuple(summary["weights"]) != DEFAULT:
            raise ValueError("Unknown dataset schema or weighting")
        with (root / "manifest.jsonl").open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                name = row["id"]
                if not name or name in (".", "..") or Path(name).name != name:
                    raise ValueError("Invalid design ID")
                folder = root / name
                path = folder / "circuit.json"
                fingerprint = digest(path)
                if fingerprint != row["circuit_sha256"] or fingerprint in seen:
                    raise ValueError(f"Duplicate or changed circuit: {name}")
                seen.add(fingerprint)
                c = Circuit.load(path)
                source = json.loads((folder / "source.json").read_text(encoding="utf8"))
                if source["format"] == "synthetic":
                    index = source["seed"] - summary["seed"]
                    if not 0 <= index < summary["count"] or c != generate(
                        len(c.macros), source["mode"], source["seed"]
                    ):
                        raise ValueError(f"Generator mismatch: {name}")
                    split = _split(index)
                elif (
                    source["format"] == "yosys-lef"
                    and source["circuit_sha256"] == fingerprint
                ):
                    split = "test"
                else:
                    raise ValueError(f"Unknown or changed source: {name}")
                if (row["split"], row["format"], row["macros"], row["nets"]) != (
                    split,
                    source["format"],
                    len(c.macros),
                    len(c.nets),
                ):
                    raise ValueError(f"Incorrect manifest for {name}")
                splits[split] += 1
                count = _verify_labels(folder, c, row["labels"], summary)
                legal += count
                failed += len(row["labels"]) - count
        if not seen or (dict(splits), legal, failed) != (
            summary["splits"],
            summary["legal"],
            summary["failed"],
        ):
            raise ValueError("Summary mismatch")
    except (TypeError, KeyError, AttributeError) as e:
        raise ValueError(f"Malformed dataset: {e}") from e
    print(
        f"Verified {len(seen)} circuits, {legal} legal placements, {failed} recorded failures"
    )
