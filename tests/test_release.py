import json
import tomllib
from pathlib import Path

import pytest

from siliconmind import __version__, cli, launcher

ROOT = Path(__file__).resolve().parents[1]


def test_release_versions(capsys):
    expected = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
        "version"
    ]
    assert expected == __version__
    for file in ("package.json", "package-lock.json"):
        assert json.loads((ROOT / "web" / file).read_text())["version"] == expected
    for entry in (cli.main, launcher.main):
        with pytest.raises(SystemExit) as exc:
            entry(["--version"])
        assert exc.value.code == 0
        assert capsys.readouterr().out.strip() == f"SiliconMind {expected}"


def test_web_launcher(tmp_path, monkeypatch, capsys):
    uvicorn = pytest.importorskip("uvicorn")
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    static = tmp_path / "app"
    runs = tmp_path / "data"
    args = ["--port", "8088", "--runs", str(runs), "--static", str(static)]
    with pytest.raises(SystemExit):
        launcher.main(args)
    assert "Build the interface" in capsys.readouterr().err
    static.mkdir()
    (static / "index.html").write_text("workbench")

    def serve(app, host, port):
        assert (host, port) == ("127.0.0.1", 8088)
        with TestClient(app) as client:
            assert client.get("/").text == "workbench"
            assert client.get("/api/info").json()["version"] == __version__
            assert client.get("/api/studies").json() == []

    monkeypatch.setattr(uvicorn, "run", serve)
    launcher.main(args)
    assert (runs / "workbench").is_dir()


@pytest.mark.parametrize("port", ["0", "65536"])
def test_web_port(port, capsys):
    with pytest.raises(SystemExit):
        launcher.main(["--port", port])
    assert "Port must be" in capsys.readouterr().err


def test_license_consistency():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    package = json.loads((ROOT / "web/package.json").read_text())
    lock = json.loads((ROOT / "web/package-lock.json").read_text())
    assert (
        project["license"]
        == package["license"]
        == lock["packages"][""]["license"]
        == "Apache-2.0"
    )
    assert set(project["license-files"]) == {"LICENSE", "THIRD_PARTY.md"}
    assert "END OF TERMS AND CONDITIONS" in (ROOT / "LICENSE").read_text()
