# SiliconMind

SiliconMind is a Python toolkit for VLSI macro placement research. Version 0.1
generates synthetic circuits, places rectangular macros on a die, checks legality
and measures weighted half-perimeter wirelength (HPWL).

## Run the first experiment

On macOS with Apple Silicon, use a native ARM64 Python 3.11 installation.
From the checkout, run these commands in Terminal.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
mkdir -p runs
siliconmind generate runs/input.json --macros 24 --mode hierarchical --seed 7
siliconmind place runs/input.json runs/placed.json --seed 42
siliconmind check runs/placed.json
siliconmind plot runs/placed.json runs/placement.png
```

With uv installed, the first three commands can also be run as
`uv venv --python 3.11`, `source .venv/bin/activate` and `uv pip install -e '.[dev]'`.
After installation the experiment runs entirely on the CPU, offline.

![Example generated floorplan with connectivity](docs/placement.png)

To compare placements fairly, reuse input.json and vary only the placement seed.
Choose random, clustered or hierarchical connectivity with `--mode`.
The check command exits with a nonzero status for illegal placements.
The plot shows connectivity. Actual routing and optimization are future work.

## Development

```sh
ruff check .
ruff format --check .
python -m pytest -q
```

See the [experiment notes](docs/research.md) for assumptions and the
[roadmap](ROADMAP.md) for planned comparisons.
