"""Check the distribution pair against the checkout and write SHA256SUMS."""

import hashlib
import json
import tarfile
import tomllib
from argparse import ArgumentParser
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def check(folder):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    version = project["version"]
    package = json.loads((ROOT / "web/package.json").read_text())
    lock = json.loads((ROOT / "web/package-lock.json").read_text())
    if any(
        item["version"] != version for item in (package, lock, lock["packages"][""])
    ):
        raise ValueError("Python and web versions differ")
    license_id = project["license"]
    if any(
        item.get("license") != license_id for item in (package, lock["packages"][""])
    ):
        raise ValueError("Python and web licenses differ")
    stem = "siliconmind-" + version
    source = folder / (stem + ".tar.gz")
    wheel = folder / (stem + "-py3-none-any.whl")
    if set(folder.glob("*.whl")) != {wheel} or set(folder.glob("*.tar.gz")) != {source}:
        raise ValueError("Expected one matching wheel and source archive")
    code = {
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "siliconmind").iterdir()
        if p.suffix in (".py", ".tcl")
    }
    required = (
        code
        | set(project["license-files"])
        | {
            "README.md",
            project["readme"],
            "pyproject.toml",
            "ROADMAP.md",
            "uv.lock",
            "MANIFEST.in",
            "web/package.json",
            "web/package-lock.json",
            "web/next.config.mjs",
            "web/smoke.mjs",
            "tools/check_release.py",
        }
    )
    for directory, patterns in (
        ("docs", ("*.md", "*.png")),
        ("web/app", ("*.jsx", "*.css", "*.svg")),
        ("examples", ("*.v", "*.sh")),
        ("tests", ("*.py",)),
    ):
        required.update(
            p.relative_to(ROOT).as_posix()
            for pattern in patterns
            for p in (ROOT / directory).glob(pattern)
        )
    with tarfile.open(source) as archive:
        for entry in archive:
            path = Path(entry.name)
            if (
                path.is_absolute()
                or path.parts[0] != stem
                or set(path.parts)
                & {
                    "..",
                    "runs",
                    ".venv",
                    "node_modules",
                    "__pycache__",
                    ".env",
                    ".git",
                    "out",
                    ".next",
                }
                or not (entry.isfile() or entry.isdir())
            ):
                raise ValueError(f"Unexpected source path {path}")
        for name in sorted(required):
            if (
                archive.extractfile(f"{stem}/{name}").read()
                != (ROOT / name).read_bytes()
            ):
                raise ValueError(f"Stale source archive file {name}")
    with ZipFile(wheel) as archive:
        info = stem + ".dist-info/"
        metadata = BytesParser().parsebytes(archive.read(info + "METADATA"))
        if metadata["Version"] != version or metadata["Name"] != project["name"]:
            raise ValueError("Wrong package metadata")
        if metadata["License-Expression"] != license_id:
            raise ValueError("Missing or incorrect wheel license")
        for file in project["license-files"]:
            if archive.read(info + "licenses/" + file) != (ROOT / file).read_bytes():
                raise ValueError(f"Incorrect wheel notice {file}")
        if (
            metadata["Description-Content-Type"] != "text/markdown"
            or metadata["Summary"] != project["description"]
        ):
            raise ValueError("Incorrect package description metadata")
        description = archive.read(info + "METADATA").decode().split("\n\n", 1)[1]
        if description.strip() != (ROOT / project["readme"]).read_text().strip():
            raise ValueError("Incorrect PyPI project description")
        entries = archive.read(info + "entry_points.txt").decode()
        for name, target in project["scripts"].items():
            if f"{name} = {target}" not in entries.splitlines():
                raise ValueError(f"Missing entry point {name}")
        if {n for n in archive.namelist() if not n.startswith(info)} != code:
            raise ValueError("Unexpected wheel content")
        for name in code:
            if archive.read(name) != (ROOT / name).read_bytes():
                raise ValueError(f"Stale wheel file {name}")
    sums = "".join(
        f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
        for file in (source, wheel)
    )
    (folder / "SHA256SUMS").write_text(sums)
    print(sums, end="")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    check(parser.parse_args().folder)
