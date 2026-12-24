# SiliconMind

SiliconMind is a Python toolkit for VLSI macro placement research. Version 0.9.8
generates synthetic circuits, places rectangular macros on a die, checks legality
and optimizes weighted half-perimeter wirelength (HPWL), estimated routing
demand and local area utilization. The [OpenROAD study](docs/v08.md) compares
seven placement methods using detailed routes and extracted setup and hold timing.
The [v0.9 benchmark](docs/v09.md) tests critical-path weighting, GraphSAGE
and timing repair under equal placement time. In [v0.9.1](docs/v091.md)
we compare directed and undirected GraphSAGE with classical annealing on
1,033–5,267 cells using global routing after repair. The
[v0.9.2 study](docs/v092.md) compares load-weighted GraphSAGE with classical
SA, measures incremental timing repair and validates a subset with extracted RC.
In [v0.9.3](docs/v093.md), GraphSAGE learns how timing changes during repair
and guides selected Timing SA moves. A matched classical control tests how
much the learned priorities contribute.
The [v0.9.4 experiment](docs/v094.md) uses post-repair timing to train
GraphSAGE to choose among legal destinations and compares it with Timing
SA and the repair hybrid under equal search budgets.
In [v0.9.5](docs/v095.md), GraphSAGE learns a bounded correction to the
wirelength ranking and refreshes its cell embeddings halfway through search.
The [v0.9.6 study](docs/v096.md) samples choices during annealing and tests
whether a confidence threshold improves GraphSAGE overrides.
The [v0.9.7 benchmark](docs/v097.md) compares Timing SA and all four
hybrids on three ISCAS’89 designs under two placement budgets.

## Timing-aware placement

[The v0.9.8 validation](docs/v098.md) compares four finalists on four
held-out circuits. The new `siliconmind place-timing` command defaults
to Timing SA for mapped Nangate45 netlists. It requires OpenROAD.
The repair hybrid, MoveRank and Residual SAGE are optional learned solvers.

## Open the interactive workbench

Use Python 3.11 and Node.js 22 from the checkout. With a virtual environment
active, install the local web service and build the Next.js interface once.

```sh
python -m pip install -e '.[workbench,ml]'
npm ci --prefix web
npm --prefix web run build
siliconmind-web
```

Open [SiliconMind on localhost](http://127.0.0.1:8070/). Compare two
placements, inspect cells and heatmaps, follow convergence and export
results. For classical algorithms alone, install `.[workbench]`. Trained
checkpoints are local. The [workbench guide](docs/v07.md) explains how
to enable the neural solvers and reproduce the example.

[![SiliconMind workbench comparing two GASA versions](docs/v07.png)](docs/v07.md)

## Run the first command-line experiment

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
The plot shows connectivity. Routing remains future work.

## Compare all five placers

```sh
siliconmind place runs/input.json runs/multi.json --algorithm multi --seed 42
siliconmind check runs/multi.json
siliconmind compare runs/input.json runs/comparison.png --seed 42
siliconmind benchmark runs/results.csv --sizes 24 64 100 --trials 10
```

Choose `random` (the original default), `bottom-left`, `greedy`, `anneal` or
`multi`. Only multi changes its placement decisions with `--weights`.
The default is 50% HPWL, 30% routing hotspots and 20% density imbalance.
Try a stronger preference for short connections with this command.

```sh
siliconmind place runs/input.json runs/wire.json --algorithm multi --seed 42 --weights 80 15 5
```

Pass the same weights to `compare` or `benchmark` to score every method
under that preference. Compare raw metrics across weight settings.
The CSV includes seeds, weights, objective components, timing and failures.

![Macro layouts and shared-scale heatmaps for five algorithms](docs/multi.png)

See [v0.3 results and metric definitions](docs/v03.md) and the
[original v0.2 experiment](docs/v02.md).

## Build a placement dataset

```sh
siliconmind dataset runs/training --sizes 24 64 100 --count 10
siliconmind verify-dataset runs/training
```

To include a real synthesized circuit, follow the [GCD walkthrough](docs/v04.md).
It covers mapped Yosys JSON, LEF dimensions, generated labels, split rules,
and the limits of the placement model.

## Learn from placement pairs

Install the optional PyTorch extra with `python -m pip install -e '.[ml]'`.
Use the dataset created above to train GraphSAGE and a cell-only baseline.

```sh
siliconmind train-sage runs/training runs/model --epochs 150 --seed 42
siliconmind predict-sage runs/training/hierarchical-24-16/random.json runs/model/sage.json runs/predictions.json
```

The predictions file contains 32-dimensional cell embeddings and suggested
movements in fractions of the die dimensions. It must be checked for legality
before using any moves. See the [training walkthrough and results](docs/v05.md).

## Run graph-assisted adaptive simulated annealing

With the model from the previous step, run a placement or a paired benchmark.
Use new output paths for the trace and benchmark.

```sh
siliconmind place runs/input.json runs/gasa.json --algorithm gasa --seed 42 --checkpoint runs/model/sage.json --trace runs/trace.json
siliconmind compare runs/input.json runs/placements.png --seed 42 --checkpoint runs/model/sage.json
siliconmind benchmark-gasa runs/comparison-v06 --checkpoint runs/model/sage.json
```

The v0.6 benchmark includes all five classical methods, GASA and three
controls. [Read the algorithm and results](docs/v06.md) before choosing
a solver. Graph guidance had mixed results in the first experiment.

## Compare GASA v0.6.1 with v0.6

Use a dataset with random and multi-objective placements. Training creates
three models. Their agreement controls how frequently the solver tries a
guided move. The solver checks up to six destinations and refreshes predictions
each quarter of the search.

```sh
siliconmind train-sage runs/training runs/ensemble --ensemble
siliconmind place runs/input.json runs/revised.json --algorithm gasa-061 --checkpoint runs/ensemble/ensemble.json --seed 42
siliconmind benchmark-061 runs/study --checkpoint runs/model/sage.json --ensemble runs/ensemble/ensemble.json
```

See [the v0.6.1 evaluation](docs/v061.md) for independent designs, timing
budgets, paired metrics, and directions for adding mapped circuits.

## Isolate the effects of GraphSAGE

Use the same trained ensemble to compare nine search variants over three
starts per circuit. The timed run compares the three main controls serially.

```sh
siliconmind ablate runs/steps --ensemble runs/ensemble/ensemble.json --workers 4
siliconmind ablate runs/time --ensemble runs/ensemble/ensemble.json --timed
```

See the [v0.6.2 ablation report](docs/v062.md) for paired effects, uncertainty
and instructions for including mapped designs.

## Rank legal moves with GraphSAGE

Version 0.6.3 learns the change in the default weighted score for individual
relocations. Use the ML extra and a verified dataset with random and multi
placements. The solver scores the selected move exactly before acceptance.

```sh
siliconmind train-quality runs/training runs/quality
siliconmind place runs/input.json runs/ranked.json --algorithm gasa-063 --seed 42 --checkpoint runs/quality/quality.json --trace runs/ranking.json
```

See the [move quality study](docs/v063.md) for training targets, a worked
example and comparisons with displacement GASA, classical searches, a
feature-only model and exact candidate scoring.

## Compare solvers under equal runtime

Version 0.6.4 reuses the v0.6.3 checkpoint. It indexes occupied space,
batches predictions across cells and adjusts how often it uses the network
and how many alternatives it considers. The placement command uses a fixed
step count. The benchmark runs each method separately with a wall-clock limit.

```sh
siliconmind place runs/input.json runs/efficient.json --algorithm gasa-064 --seed 42 --checkpoint runs/quality/quality.json --trace runs/efficient-trace.json
siliconmind benchmark-064 runs/efficiency --quality runs/quality/quality.json
```

See the [runtime study](docs/v064.md) for the indexed classical control,
candidate-count experiments and mapped circuit results.

## Development

```sh
ruff check .
ruff format --check .
python -m pytest -q
```

See the [experiment notes](docs/research.md) for assumptions and the
[roadmap](ROADMAP.md) for planned comparisons.
