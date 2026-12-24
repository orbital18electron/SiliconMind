import json
from dataclasses import asdict, replace

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from siliconmind.generate import generate
from siliconmind.model import Circuit
from siliconmind.objective import Grid, score
from siliconmind.placement import place, validate
from siliconmind.workbench import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        yield client


DEFAULTS = {
    "source": "hierarchical",
    "cells": 10,
    "design_seed": 18,
    "seed": 53,
    "methods": ["adaptive-sa", "indexed-sa"],
    "mode": "steps",
    "amount": 9,
}


def compare(client, **kwargs):
    response = client.post("/api/run", json={**DEFAULTS, **kwargs})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.iter_lines()]
    assert "start" in events[0]
    assert "done" in events[-1], events[-1]
    key = events[-1]["done"]
    saved = client.get("/api/history/" + key).json()
    assert saved["results"] == [e["result"] for e in events if "result" in e]
    return saved, events


@pytest.mark.parametrize(
    "methods",
    [
        ["adaptive-sa", "indexed-sa"],
        ["multi", "weighted-sa"],
        ["anneal", "greedy"],
        ["random", "bottom-left"],
    ],
)
def test_compare_and_rescore(client, methods):
    data, events = compare(client, methods=methods)
    c = generate(10, "hierarchical", 18)
    ref = Grid(place(c, 53)).metrics()
    for result in data["results"]:
        macros = tuple(
            replace(m, x=x, y=y)
            for m, (x, y) in zip(c.macros, result["positions"], strict=True)
        )
        final = replace(c, macros=macros)
        validate(final)
        grid = Grid(final)
        assert result["fill"] == grid.fill
        assert result["demand"] == grid.demand
        assert result["score"] == pytest.approx(score(grid.metrics(), ref))
        assert result["trace"][-1]["score"] == pytest.approx(result["score"])
        if methods[0] != "random":
            assert result["trace"][-1]["step"] == 90
            assert any("point" in event for event in events)
    assert client.get("/api/history").json()[0]["id"] == data["id"]


def test_limits_and_time(client):
    assert "gasa-064" not in client.get("/api/info").json()["enabled"]
    for change in (
        {"cells": 513},
        {"mode": "time", "amount": 25},
        {"methods": ["random", "random"]},
        {"methods": ["invalid", "indexed-sa"]},
        {"source": "../x"},
    ):
        assert client.post("/api/run", json={**DEFAULTS, **change}).status_code == 422
    timed, _ = compare(client, mode="time", amount=1)
    assert all(r["ms"] >= 10 for r in timed["results"])
    assert client.get("/api/history/unknown").status_code == 404


def test_import(client):
    data = asdict(generate(6, "random", 62))
    assert (
        client.post("/api/upload", json={"name": "bad", "source": "{}"}).status_code
        == 422
    )
    res = client.post(
        "/api/upload", json={"name": "example.json", "source": json.dumps(data)}
    )
    key = res.json()["key"]
    result, _ = compare(client, source=key)
    assert Circuit.from_dict(result["circuit"]) == generate(6, "random", 62)
    assert result["name"] == "example.json"
    cell = {"type": "GATE", "connections": {"A": [5]}}
    source = {"modules": {"top": {"cells": {"x": cell, "y": cell}}}}
    res = client.post(
        "/api/upload",
        json={
            "name": "top.json",
            "source": json.dumps(source),
            "lef": "MACRO GATE\nSIZE 2 BY 1 ;\nEND GATE",
            "top": "top",
        },
    )
    assert res.json()["cells"] == 2


def test_quality_inspector(tmp_path, client):
    pytest.importorskip("torch")
    from siliconmind.objective import DEFAULT
    from siliconmind.quality import TASK, Quality
    from siliconmind.sage import FEATURES
    from siliconmind.workbench import QUALITY

    path = tmp_path / QUALITY
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "task": TASK,
                "local": False,
                "features": FEATURES,
                "objective": DEFAULT,
                "weights": {k: v.tolist() for k, v in Quality().state_dict().items()},
            }
        )
    )
    run, _ = compare(client, methods=["gasa-064", "gasa-063"])
    c = Circuit.from_dict(run["circuit"])
    result = run["results"][0]
    placed = tuple(
        replace(m, x=x, y=y)
        for m, (x, y) in zip(c.macros, result["positions"], strict=True)
    )
    ref = Grid(place(c, DEFAULTS["seed"])).metrics()
    moves = client.get(f"/api/history/{run['id']}/moves?slot=0&cell=0").json()
    assert moves and moves == sorted(moves, key=lambda m: m["predicted"])
    for move in moves:
        x, y = move["position"]
        new = replace(c, macros=(replace(placed[0], x=x, y=y), *placed[1:]))
        validate(new)
        assert move["actual"] == pytest.approx(
            score(Grid(new).metrics(), ref) - result["score"]
        )


def test_physical_artifacts(client, tmp_path):
    assert client.get("/api/physical").status_code == 404
    home = tmp_path / "v08"
    (home / "sample").mkdir(parents=True)
    (home / "summary.json").write_text(
        json.dumps({"rows": [{"folder": "sample"}, {"folder": ".."}]})
    )
    (home / "sample" / "setup.rpt").write_text("path")
    assert client.get("/api/physical/0/setup.rpt").text == "path"
    assert client.get("/api/physical/0/settings.json").status_code == 422
    for i in [-1, 1, 2]:
        assert client.get(f"/api/physical/{i}/setup.rpt").status_code == 404


def test_study_switch(client, tmp_path):
    for key in ("v08", "v09"):
        root = tmp_path / key
        (root / "example").mkdir(parents=True)
        (root / "summary.json").write_text(
            json.dumps({"rows": [{"folder": "example"}]})
        )
        (root / "example" / "setup.rpt").write_text(key)
    assert client.get("/api/studies").json() == ["v09", "v08"]
    path = "/api/physical/0/setup.rpt"
    assert client.get(path).text == "v08"
    assert client.get(path + "?study=v09").text == "v09"
    assert client.get(path + "?study=other").status_code == 422


def test_global_study(client, tmp_path):
    root = tmp_path / "v091"
    (root / "run").mkdir(parents=True)
    (root / "summary.json").write_text(json.dumps({"rows": [{"folder": "run"}]}))
    (root / "run" / "setup.rpt").write_text("global")
    assert client.get("/api/studies").json() == ["v091"]
    assert client.get("/api/physical/0/setup.rpt?study=v091").text == "global"
    assert client.get("/api/physical/0/geometry?study=v091").status_code == 404


@pytest.mark.parametrize("study", ["v092", "v093", "v094", "v095", "v096"])
def test_repair_and_extraction_reports(client, tmp_path, study):
    root = tmp_path / study
    sample = root / "sample"
    for phase in ("closed", "detail"):
        (sample / phase).mkdir(parents=True)
        (sample / phase / "setup.rpt").write_text(phase)
    row = {
        "folder": "sample",
        "design": "crc16",
        "seed": 47,
        "method": "electrical",
        "setup_ns": 1,
    }
    cfg = {
        "clock_ns": 1,
        "designs": {"crc16": "hash"},
        "labels": {"electrical": "Electrical SAGE"},
    }
    (root / "summary.json").write_text(json.dumps({"rows": [row], "settings": cfg}))
    (root / "detail.json").write_text(
        json.dumps({"rows": [dict(row, setup_ns=2)], "flow": "x"})
    )
    assert client.get("/api/studies").json() == [study, study + "-detail"]
    assert (
        client.get(f"/api/physical?study={study}-detail").json()["rows"][0]["setup_ns"]
        == 2
    )
    assert client.get(f"/api/physical/0/setup.rpt?study={study}").text == "closed"
    assert (
        client.get(f"/api/physical/0/setup.rpt?study={study}-detail").text == "detail"
    )
    assert client.get(f"/api/physical/0/geometry?study={study}").status_code == 404


def test_only_attach_matching_live_audit(client, tmp_path):
    from siliconmind.netlist import digest

    study = tmp_path / "v096"
    extra = tmp_path / "v096-override"
    study.mkdir()
    extra.mkdir()
    settings = study / "settings.json"
    settings.write_text("{}")
    (study / "summary.json").write_text('{"rows":[]}')
    payload = {"study": digest(settings), "comparison": {"overrides": 2}}
    (extra / "summary.json").write_text(json.dumps(payload))
    assert client.get("/api/physical?study=v096").json()["override_audit"] == payload
    settings.write_text('{"seeds":[1]}')
    assert "override_audit" not in client.get("/api/physical?study=v096").json()


def test_budget_report_links(client, tmp_path):
    home = tmp_path / "v097"
    rows = []
    for seconds in (1.5, 4.5):
        folder = home / str(seconds) / "sample" / "closed"
        folder.mkdir(parents=True)
        (folder / "hold.rpt").write_text(str(seconds))
        rows.append({"budget_s": seconds, "folder": "sample"})
    (home / "summary.json").write_text(json.dumps({"rows": rows}))
    assert client.get("/api/studies").json() == ["v097"]
    assert client.get("/api/physical/1/hold.rpt?study=v097").text == "4.5"
    assert client.get("/api/physical/0/hold.rpt?study=v097").text == "1.5"
    assert client.get("/api/physical/0/geometry?study=v097").status_code == 404


def test_selection_paths_preserve_budget_and_phase(client, tmp_path):
    root = tmp_path / "v098"
    rows = []
    for t in (1.5, 4.5):
        for phase in ("closed", "detail"):
            folder = root / str(t) / "case" / phase
            folder.mkdir(parents=True)
            (folder / "setup.rpt").write_text(f"{t} {phase}")
        rows.append({"folder": "case", "design": "chip", "budget_s": t})
    cfg = {
        "labels": {"timing-sa": "Timing SA"},
        "designs": {"chip": "x"},
        "seconds": 4.5,
        "clock_ns": 1,
    }
    data = {
        "budgets": [cfg],
        "rows": rows,
        "detail": {"flow": "hash", "rows": [{"folder": "case"}]},
    }
    (root / "summary.json").write_text(json.dumps(data))
    assert client.get("/api/studies").json() == ["v098", "v098-detail"]
    url = "/api/physical/0/setup.rpt?study=v098"
    assert client.get(url).text == "1.5 closed"
    assert client.get(url + "-detail").text == "4.5 detail"
