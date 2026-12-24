# SiliconMind

**[Research platform v1.3](https://siliconmind-research.vercel.app/) · Python package v1.0.0 · Python 3.11 · [Apache License 2.0](LICENSE)**

**An independent research project by Vrishank Moharana**

SiliconMind is a CPU-based Python toolkit for studying how to place cells on a chip.
Its central question is whether a graph neural network can guide simulated annealing
to a better layout than a classical solver can find in the same amount of time.
You can generate circuits, import mapped logic, compare legal placements and
measure how much of a placement advantage survives routing and timing repair.

[Install from PyPI](https://pypi.org/project/siliconmind/) · [Read the 10-page preprint](https://github.com/orbital18electron/SiliconMind/blob/main/docs/SiliconMind-IEEE-preprint.pdf) · [Release notes](docs/v100.md) · [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md)

## Explore online

[Run the live solver](https://siliconmind-research.vercel.app/#demo) · [Explore benchmarks](https://siliconmind-research.vercel.app/#benchmarks) · [Read the paper](https://siliconmind-research.vercel.app/#paper)

The [v1.3 browser solver](docs/v13.md) generates circuits of 4–128 cells and
runs GraphSAGE-guided annealing directly on your device. Choose **GASA ·
GraphSAGE** and run placement to see how many candidate moves the network
scores. Pause or single-step the search, explore 3D heatmaps and export the
best legal layout as JSON.

Choose **Compare all** to run five methods from the same seeded start under
equal proposal counts or equal time. On 27 fresh synthetic circuits, GASA's
mean paired gain against adaptive SA was +0.95% at equal steps and −0.89%
at equal time. Both intervals include zero. See the [browser experiment](docs/v13.md#browser-experiment).

Switch between 1.5 s and 4.5 s search budgets to see how the timing results
change. Use the local workbench for imported designs and trained models.

## Try it in a minute

With Python 3.11 or later, run these commands in a writable directory.
The core CLI runs without a GPU, PyTorch or OpenROAD.

```sh
python -m pip install siliconmind
siliconmind generate input.json --macros 24 --mode hierarchical --seed 7
siliconmind place input.json random.json --algorithm random --seed 42
siliconmind place input.json multi.json --algorithm multi --seed 42
siliconmind check multi.json
siliconmind plot multi.json placement.png
```

This example produces two legal layouts for the same 24 macros and 48 nets.
With v1.0.0 the random layout has a half-perimeter wirelength (HPWL) of 4,656
and the multi-objective layout scores 2,841. The PNG lets you inspect the result.
The benchmark results below show why shorter estimated wiring alone can be misleading.

## What SiliconMind measures

![SiliconMind workbench comparing placement and congestion](docs/v07-congestion.png)

| Research stage | What you can investigate |
|---|---|
| [Geometry](docs/research.md) and [classical placement](docs/v02.md) | Compare seeded random, bottom-left, greedy and simulated annealing on weighted multi-pin nets. Validate boundaries and overlap independently. |
| [Multi-objective search](docs/v03.md) | Balance wirelength, congestion hotspots and density variation. The weighted solver won all 90 default-score comparisons while using more wirelength than greedy in every case. |
| [Circuit data](docs/v04.md) and [GraphSAGE](docs/v05.md) | Parse mapped Yosys JSON and LEF sizes, build train/validation/test splits by circuit and predict displacement from cell and net neighborhoods. |
| [GASA](docs/v06.md) and [ablation studies](docs/v062.md) | Separate the effects of learned guidance, retries and [move ranking](docs/v063.md). Compare against an [indexed classical solver](docs/v064.md) at equal runtime. |
| [Workbench](docs/v07.md) and [OpenROAD](docs/v08.md) | Inspect layouts, heatmaps and routed paths locally. Compare estimated wirelength with actual routing and timing using external platform files. |
| [Timing-aware search](docs/v09.md) | Use critical paths, [directed messages](docs/v091.md), [electrical features](docs/v092.md) and [repair predictions](docs/v093.md) to guide placement. |
| [MoveRank](docs/v094.md), [Residual SAGE](docs/v095.md) and [Live SAGE](docs/v096.md) | Rank legal moves using post-repair labels, correct a wirelength heuristic or override it selectively using examples from live searches. |

## Does learned guidance help?

The answer depends on the comparison. On 72 synthetic starts, optimized GASA
improved the mean paired objective by 8.48% over its predecessor. Its gain
against indexed adaptive annealing was −1.02% (95% interval −2.38% to +0.06%).

For mapped designs we measured worst setup slack after global routing and
repair. Positive differences favor the learned solver. Both columns use
4.5 seconds of search per solver, excluding downstream physical analysis.

| Gain over Timing SA | [3 exploratory designs](docs/v097.md) | [4 additional designs](docs/v098.md) |
|---|---:|---:|
| Repair hybrid | +24.4 ps | +7.01 ps |
| MoveRank | +105.1 ps | −0.29 ps |
| Residual SAGE | +110.2 ps | +1.23 ps |

The two studies cover 250 placements across two budgets. In validation, each
finalist closed 10 of 20 starts per budget. The 16 detailed routes revisit
one selected start per design and solver. These single-corner results support
**Timing SA as the default for mapped designs**. Learned solvers remain
available for experiments. The benchmarks use research constraints and
cannot establish industrial timing signoff.

## Build from source

Use the repository or unpack the source archive. Run these commands
from its root. The tested environment uses Python 3.11 on Apple Silicon.
With uv, the committed lockfile selects the Python dependencies.

```sh
uv sync --locked --python 3.11 --extra workbench
source .venv/bin/activate
siliconmind --version
```

Alternatively, create a Python 3.11 virtual environment and run
`python -m pip install -e '.[workbench]'`. For the CLI alone use
`python -m pip install -e .`. Add the `ml` extra for PyTorch. For
example, use `uv sync --locked --python 3.11 --extra workbench --extra ml`.
Include every extra you want to retain when repeating `uv sync`.

| Goal | Start with | Requirements |
|---|---|---|
| Compare macro placements | [First experiment](#run-the-first-command-line-experiment) | Python |
| Run the graphical interface | [Workbench](docs/v07.md) | Workbench extra, Node.js 22 for the build |
| Learn from circuits | [Dataset](docs/v04.md) and [GraphSAGE](docs/v05.md) | ML extra for training |
| Place a clocked design | [Timing SA](docs/v098.md) | Mapped Yosys JSON, Nangate45, OpenROAD |
| Evaluate physical timing | [OpenROAD](docs/v08.md) and [timing repair](docs/v093.md) | External EDA tools and platform files |

## Timing-aware placement

`siliconmind place-timing` defaults to Timing SA. The repair hybrid,
MoveRank and Residual SAGE load optional trained models. All four
methods closed 10 of 20 starts at each budget in the [held-out
validation](docs/v098.md). See the [research summary](docs/paper.md)
for why we retained the classical default.

## Open the interactive workbench

With the workbench extra installed and Node.js 22 available, run

```sh
npm ci --prefix web
npm --prefix web run build
siliconmind-web
```

Open [SiliconMind on localhost](http://127.0.0.1:8070/). Compare two
placements, inspect cells and heatmaps, follow convergence and export
results. The interface starts with classical methods if no learned
checkpoints are present. The [workbench guide](docs/v07.md) explains
how to enable neural solvers and reproduce the example.

[![SiliconMind workbench comparing two GASA versions](docs/v07.png)](docs/v07.md)

## Run the first command-line experiment

With the virtual environment active, run

```sh
mkdir -p runs
siliconmind generate runs/input.json --macros 24 --mode hierarchical --seed 7
siliconmind place runs/input.json runs/placed.json --seed 42
siliconmind check runs/placed.json
siliconmind plot runs/placed.json runs/placement.png
```

After installation the experiment runs entirely on the CPU, offline.

![Example generated floorplan with connectivity](docs/placement.png)

To compare placements fairly, reuse input.json and vary only the placement seed.
Choose random, clustered or hierarchical connectivity with `--mode`.
The check command exits with a nonzero status for illegal placements.
The plot shows logical connectivity. Use OpenROAD for routed wires.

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
uv sync --locked --python 3.11 --extra dev --extra workbench --extra ml
source .venv/bin/activate
ruff check .
ruff format --check .
python -m pytest -q
```

See the [experiment notes](docs/research.md) for assumptions and the
[roadmap](ROADMAP.md) for planned comparisons.


## License

SiliconMind’s original code is available under the [Apache License 2.0](LICENSE).
See [third-party components](THIRD_PARTY.md) for dependencies and external
research inputs. The distribution excludes third-party netlists, platform
installations, checkpoints and private experiment data.
