"""Keep the optional web dependencies out of the core CLI."""

from argparse import ArgumentParser
from pathlib import Path

from . import __version__


def main(argv=None):
    parser = ArgumentParser(description="Serve the SiliconMind workbench on localhost")
    parser.add_argument(
        "--version", action="version", version=f"SiliconMind {__version__}"
    )
    parser.add_argument("--port", type=int, default=8070)
    parser.add_argument(
        "--static", type=Path, default=Path("web/out"), help="Built Next.js export"
    )
    parser.add_argument(
        "--runs", type=Path, default=Path("runs"), help="Experiment directory"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    try:
        import uvicorn

        from .workbench import create_app
    except ModuleNotFoundError as error:
        if error.name not in {"fastapi", "uvicorn", "pydantic", "starlette"}:
            raise
        parser.error(
            "Install the workbench extra with python -m pip install '.[workbench]'"
        )
    if not (args.static / "index.html").is_file():
        parser.error(
            "Build the interface from the source directory with npm ci --prefix web and npm --prefix web run build, or set --static"
        )
    uvicorn.run(create_app(args.runs, args.static), host="127.0.0.1", port=args.port)
