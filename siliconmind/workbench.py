"""Loopback-only experiment workbench. All run artifacts stay under runs/."""

import json
import platform
import sys
from argparse import ArgumentParser
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from queue import Queue
from random import Random
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import perf_counter
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .classical import Budget, bottom_left, observer, refine
from .efficient import efficient
from .gasa import load_guide, optimize
from .generate import generate
from .model import Circuit
from .moves import candidates, features, preview, ranked
from .netlist import digest, parse_yosys
from .objective import DEFAULT, Grid, Metrics, score
from .placement import place, validate
from .refresh import improved, load_ensemble

LABELS = {
    "gasa-064": "GASA v0.6.4",
    "gasa-063": "GASA v0.6.3",
    "gasa-061": "GASA v0.6.1",
    "gasa": "GASA v0.6",
    "indexed-sa": "Indexed adaptive SA",
    "adaptive-sa": "Adaptive SA",
    "weighted-sa": "Weighted SA",
    "multi": "Multi-objective greedy",
    "anneal": "HPWL annealing",
    "greedy": "HPWL greedy",
    "bottom-left": "Bottom-left",
    "random": "Random",
}
QUALITY = "v063-graph/quality.json"
MODELS = {
    "gasa-064": QUALITY,
    "gasa-063": QUALITY,
    "gasa-061": "v061-model/ensemble.json",
    "gasa": "v05/sage.json",
}
MAPPED = {
    "accumulator": "rtl061/accum/circuit.json",
    "fifo": "rtl061/fifo/circuit.json",
    "gcd": "gcd/circuit.json",
}
ONE_SHOT = {"bottom-left", "random"}
HPWL = {"greedy", "anneal"}


class Setup(BaseModel):
    source: str = Field(
        pattern=r"^(hierarchical|random|clustered|accumulator|fifo|gcd|[a-f0-9]{32})$"
    )
    cells: int = Field(ge=2, le=512)
    seed: int = Field(ge=0, le=2**31 - 1)
    design_seed: int = Field(ge=0, le=2**31 - 1)
    methods: tuple[str, str]
    mode: Literal["steps", "time"]
    amount: int = Field(ge=1, le=300)


class Upload(BaseModel):
    name: str = Field(max_length=140)
    source: str = Field(max_length=8000000)
    lef: str = Field(default="", max_length=12000000)
    top: str = Field(default="", max_length=300)


@lru_cache(maxsize=4)
def model(path: Path, fingerprint: str):
    if path.name == "quality.json":
        from .quality import load_quality

        return load_quality(path)
    return load_ensemble(path) if path.name == "ensemble.json" else load_guide(path)


def run_solver(c, setup, method, weights):
    seed = setup.seed
    start = perf_counter()
    budget = (
        Budget(start, len(c.macros) * setup.amount / 1000)
        if setup.mode == "time"
        else None
    )
    options = {"budget": budget, "steps_per_macro": setup.amount}
    if method in ("indexed-sa", "gasa-064"):
        result, ctrl = efficient(c, seed, weights, **options)
    elif method == "gasa-063":
        result, ctrl = ranked(c, seed, weights, **options)
    elif method == "gasa-061":
        result, ctrl = improved(c, seed, weights, **options)
    elif method in ("weighted-sa", "adaptive-sa", "gasa"):
        result, ctrl = optimize(c, seed, weights, variant=method, **options)
    else:
        ctrl = None
        if method == "bottom-left":
            result = bottom_left(c)
        else:
            result = place(c, seed)
            if method != "random":
                result = refine(
                    result,
                    seed + 1,
                    method == "anneal",
                    weights=DEFAULT if method == "multi" else None,
                    **options,
                )
    elapsed = (perf_counter() - start) * 1000
    return result, elapsed, ctrl.history if ctrl else []


def metrics(c, reference):
    grid = Grid(c)
    values = grid.metrics()
    return {
        **values._asdict(),
        "score": score(values, reference),
        "fill": grid.fill,
        "demand": grid.demand,
        "positions": [m.origin for m in c.macros],
    }


def experiment(root, setup, c, name, send):
    initial = place(c, setup.seed)
    reference = Grid(initial).metrics()
    fingerprints = {m: digest(root / MODELS[m]) for m in setup.methods if m in MODELS}
    weights = {m: model(root / MODELS[m], d) for m, d in fingerprints.items()}
    if any(m in ("gasa-064", "gasa-063") for m in weights):
        from .quality import batch_predictor, predictor

        group = (c.macros[0].name, [[0.0] * 14] * 4)
        for key, trained in weights.items():
            if key == "gasa-064":
                batch_predictor(trained, initial)([group] * 4)
            if key == "gasa-063":
                predictor(trained, initial)(*group)
    for key in ("gasa", "gasa-061"):
        if key in weights:
            weights[key](initial)
    run = {
        "id": uuid4().hex,
        "created": datetime.now(UTC).isoformat(),
        "name": name,
        "setup": setup.model_dump(),
        "circuit": asdict(c),
        "reference": reference._asdict(),
        "fingerprints": fingerprints,
        "hardware": platform.machine(),
        "python": platform.python_version(),
        "version": "0.9.8",
        "results": [],
    }
    base = metrics(initial, reference)
    send({"start": run, "initial": base})

    def progress(step, fraction, best, snapshot):
        # HPWL-only algorithms have a different loss. Re-score their sampled layouts outside timing.
        if method in HPWL:
            samples.append((len(trace), snapshot))
        point = {
            "step": step,
            "progress": fraction,
            "score": None if method in HPWL else best,
        }
        trace.append(point)
        send(
            {
                "slot": slot,
                "point": point,
                "positions": [m.origin for m in snapshot.values()],
            }
        )

    for slot, method in enumerate(setup.methods):
        samples = []
        trace = [{"progress": 0, "score": base["score"], "step": 0}]
        token = observer.set(progress)
        try:
            result, elapsed, history = run_solver(c, setup, method, weights.get(method))
        finally:
            observer.reset(token)
        validate(result)
        for i, snapshot in samples:
            trace[i]["score"] = score(
                Grid(replace(c, macros=tuple(snapshot.values()))).metrics(), reference
            )
        output = metrics(result, reference)
        if method in ONE_SHOT:
            trace = [{"progress": 1, "score": output["score"], "step": 0}]
        output.update(method=method, ms=elapsed, trace=trace, history=history)
        run["results"].append(output)
        send({"slot": slot, "result": output})
    return run


def create_app(root: Path, static: Path | None = None):
    app = FastAPI(title="SiliconMind")
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )
    home = root / "workbench"
    home.mkdir(parents=True, exist_ok=True)
    busy = Lock()

    @app.middleware("http")
    async def local(request: Request, call_next):
        if request.method == "POST" and (
            request.headers.get("content-type", "").split(";")[0] != "application/json"
            or int(request.headers.get("content-length", "0")) > 24000000
        ):
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"detail": "Expected JSON up to 24 MB"}, status_code=400
            )
        return await call_next(request)

    def available():
        return [
            key
            for key in LABELS
            if key not in MODELS
            or (find_spec("torch") and (root / MODELS[key]).is_file())
        ]

    def designs():
        return {
            **{
                k: k.capitalize() if k == "accumulator" else k.upper()
                for k, v in MAPPED.items()
                if (root / v).exists()
            },
            **{p.stem: json.loads(p.read_text()) for p in home.glob("*.name")},
        }

    @app.get("/api/info")
    def info():
        bench = root / "v064/summary.json"
        return {
            "methods": LABELS,
            "enabled": available(),
            "designs": designs(),
            "benchmark": json.loads(bench.read_text()) if bench.exists() else None,
        }

    @app.get("/api/studies")
    def studies():
        keys = [
            s
            for s in (
                "v098",
                "v097",
                "v096",
                "v095",
                "v094",
                "v093",
                "v092",
                "v091",
                "v09",
                "v08",
            )
            if (root / s / "summary.json").is_file()
        ]
        for name in ("v092", "v093", "v094", "v095", "v096"):
            if name in keys and (root / name / "detail.json").is_file():
                keys.insert(keys.index(name) + 1, name + "-detail")
        if "v098" in keys:
            keys.insert(keys.index("v098") + 1, "v098-detail")
        return keys

    def physical(
        study: Literal[
            "v08",
            "v09",
            "v091",
            "v092",
            "v092-detail",
            "v093",
            "v093-detail",
            "v094",
            "v094-detail",
            "v095",
            "v095-detail",
            "v096",
            "v096-detail",
            "v097",
            "v098",
            "v098-detail",
        ] = "v08",
    ):
        if study.endswith("-detail"):
            name = study.removesuffix("-detail")
            base = physical(name)
            if name == "v098":
                settings = base["budgets"][-1]
                data = base["detail"]
                inputs = {
                    r["folder"]: r
                    for r in base["rows"]
                    if r["budget_s"] == settings["seconds"]
                }
            else:
                detail = root / name / "detail.json"
                if not detail.is_file():
                    raise HTTPException(404, "Missing detailed validation")
                data = json.loads(detail.read_text())
                settings = base["settings"]
                inputs = {r["folder"]: r for r in base["rows"]}
            rows = [{**inputs[r["folder"]], **r} for r in data["rows"]]
            settings.update(
                methods=list(settings["labels"]),
                period_ns=settings["clock_ns"],
                designs={r["design"]: settings["designs"][r["design"]] for r in rows},
                detail_flow=data["flow"],
            )
            return {"settings": settings, "rows": rows}
        path = root / study / "summary.json"
        if not path.is_file():
            raise HTTPException(404, f"No completed study in runs/{study}.")
        data = json.loads(path.read_text())
        audit = root / "v096-override" / "summary.json"
        settings = path.with_name("settings.json")
        if study == "v096" and audit.is_file() and settings.is_file():
            from .netlist import digest

            extra = json.loads(audit.read_text())
            if extra["study"] == digest(settings):
                data["override_audit"] = extra
        return data

    app.get("/api/physical")(physical)

    @app.get("/api/physical/{index}/{artifact}")
    def physical_data(
        index: int,
        artifact: Literal[
            "geometry", "setup.rpt", "hold.rpt", "routed.def", "routed.spef", "drc.rpt"
        ],
        study: Literal[
            "v08",
            "v09",
            "v091",
            "v092",
            "v092-detail",
            "v093",
            "v093-detail",
            "v094",
            "v094-detail",
            "v095",
            "v095-detail",
            "v096",
            "v096-detail",
            "v097",
            "v098",
            "v098-detail",
        ] = "v08",
    ):
        from .openroad import routing_view

        if study in (
            "v091",
            "v092",
            "v093",
            "v094",
            "v095",
            "v096",
            "v097",
            "v098",
        ) and artifact not in {
            "setup.rpt",
            "hold.rpt",
        }:
            raise HTTPException(404, "Global-route timing reports only")
        rows = physical(study)["rows"]
        if not 0 <= index < len(rows):
            raise HTTPException(404, "Unknown routed placement")
        home = (root / study.removesuffix("-detail")).resolve()
        if study in ("v097", "v098", "v098-detail"):
            home = home / str(float(rows[index]["budget_s"]))
            if home.is_symlink():
                raise HTTPException(404, "Missing budget folder")
        folder = (home / rows[index]["folder"]).resolve()
        base = (
            folder
            / (
                "closed"
                if study in ("v092", "v093", "v094", "v095", "v096", "v097", "v098")
                else "detail"
            )
            if study.startswith(
                ("v092", "v093", "v094", "v095", "v096", "v097", "v098")
            )
            else folder
        )
        if base.is_symlink():
            raise HTTPException(404, "Missing routing artifact")
        path = base / ("routed.def" if artifact == "geometry" else artifact)
        if folder.parent != home or not path.is_file() or path.is_symlink():
            raise HTTPException(404, "Missing routing artifact")
        if artifact == "geometry":
            return routing_view(path)
        return FileResponse(
            path,
            media_type="text/plain",
            filename=folder.name + "-" + artifact,
            content_disposition_type="inline",
        )

    @app.post("/api/upload")
    def upload(data: Upload):
        with TemporaryDirectory(dir=home) as temp:
            path = Path(temp) / "net.json"
            path.write_text(data.source)
            try:
                if data.lef:
                    lef = Path(temp) / "cells.lef"
                    lef.write_text(data.lef)
                    c, _ = parse_yosys(path, lef, data.top)
                else:
                    c = Circuit.load(path)
                if (
                    len(c.macros) > 512
                    or len(c.nets) > 4096
                    or sum(len(n.pins) for n in c.nets) > 16000
                ):
                    raise ValueError("Maximum 512 cells, 4096 nets and 16000 pins")
                if max(c.height, c.width) > 10**9:
                    raise ValueError("Die dimensions exceed workbench limits")
            except (
                ValueError,
                TypeError,
                AttributeError,
                ArithmeticError,
                RecursionError,
            ) as exc:
                raise HTTPException(422, f"Invalid circuit: {exc}") from exc
            key = uuid4().hex
            c.save(home / f"{key}.circuit")
            (home / f"{key}.name").write_text(json.dumps(data.name))
            return {"key": key, "name": data.name, "cells": len(c.macros)}

    @app.get("/api/history")
    def history():
        return [
            json.loads(p.read_text())
            for p in sorted(
                home.glob("*.meta"), key=lambda f: f.stat().st_mtime, reverse=True
            )
        ]

    def saved(key):
        from re import fullmatch

        if not fullmatch("[0-9a-f]{32}", key) or not (home / f"{key}.json").is_file():
            raise HTTPException(404, "Unknown experiment")
        return json.loads((home / f"{key}.json").read_text())

    @app.get("/api/history/{key}")
    def load_run(key: str):
        return saved(key)

    @app.get("/api/history/{key}/moves")
    def suggestions(key: str, slot: int, cell: int):
        if "gasa-064" not in available():
            raise HTTPException(409, "Train the move quality model first")
        run = saved(key)
        setup = Setup(**run["setup"])
        if slot not in (0, 1) or not 0 <= cell < len(run["circuit"]["macros"]):
            raise HTTPException(422, "Unknown cell or solver")
        c = Circuit.from_dict(run["circuit"])
        placed = replace(
            c,
            macros=tuple(
                replace(m, x=x, y=y)
                for m, (x, y) in zip(
                    c.macros, run["results"][slot]["positions"], strict=True
                )
            ),
        )
        grid = Grid(placed)
        m = placed.macros[cell]
        layout = {b.name: b for b in placed.macros}
        incident = [
            i
            for i, n in enumerate(placed.nets)
            if any(p.macro == m.name for p in n.pins)
        ]
        moves, _ = candidates(c, layout, m, Random(setup.seed + cell + 3))
        if not moves:
            return []
        from .quality import predictor

        path = root / QUALITY
        predict = predictor(model(path, digest(path)), placed)
        values = predict(m.name, features(grid, layout, incident, moves))
        ref = Metrics(**run["reference"])
        return sorted(
            [
                {
                    "position": b.origin,
                    "predicted": v,
                    "actual": preview(grid, layout, incident, b, ref)
                    - score(grid.metrics(), ref),
                }
                for b, v in zip(moves, values, strict=True)
            ],
            key=lambda row: row["predicted"],
        )

    def read_circuit(setup):
        key = setup.source
        if key in ("hierarchical", "random", "clustered"):
            return generate(setup.cells, key, setup.design_seed)
        path = root / MAPPED[key] if key in MAPPED else home / f"{key}.circuit"
        if not path.exists():
            raise HTTPException(404, "Circuit unavailable")
        return Circuit.load(path)

    @app.post("/api/run")
    def launch(setup: Setup):
        if len(set(setup.methods)) < 2 or not set(setup.methods) <= set(available()):
            raise HTTPException(422, "Choose two different available algorithms")
        if setup.mode == "time" and setup.amount > 20:
            raise HTTPException(422, "Maximum 20 ms per cell")
        c = read_circuit(setup)
        name = designs().get(setup.source, setup.source.capitalize())
        if not busy.acquire(blocking=False):
            raise HTTPException(409, "A comparison is already running")
        events = Queue()

        def send(data):
            events.put(json.dumps(data, allow_nan=False) + "\n")

        def worker():
            try:
                result = experiment(root, setup, c, name, send)
                key = result["id"]
                (home / f"{key}.json").write_text(json.dumps(result, allow_nan=False))
                meta = {k: result[k] for k in ("id", "created", "name", "setup")}
                meta["scores"] = [r["score"] for r in result["results"]]
                meta["count"] = len(c.macros)
                path = home / f"{key}.tmp"
                path.write_text(json.dumps(meta))
                path.replace(home / f"{key}.meta")
                send({"done": key})
            except Exception as exc:  # noqa: BLE001 - report failures to the stream before closing
                send({"error": str(exc)})
            finally:
                busy.release()
                events.put(None)

        Thread(target=worker, daemon=True).start()
        return StreamingResponse(
            iter(events.get, None), media_type="application/x-ndjson"
        )

    if static:
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


def main():
    import uvicorn

    parser = ArgumentParser()
    parser.add_argument("--port", type=int, default=8070)
    args = parser.parse_args()
    static = Path("web/out")
    if not (static / "index.html").exists():
        sys.exit("Build the interface first with npm --prefix web run build")
    uvicorn.run(create_app(Path("runs"), static), host="127.0.0.1", port=args.port)
