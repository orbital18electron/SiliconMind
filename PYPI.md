# SiliconMind

SiliconMind is a Python toolkit for **VLSI placement research**. Generate a circuit, place its cells on a chip, and compare how different algorithms trade off wirelength, routing congestion and placement density. Run reproducible experiments on a CPU or connect OpenROAD to see how a placement performs after routing and timing repair.

[Source](https://github.com/orbital18electron/SiliconMind) · [Documentation](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/README.md) · [Research paper](https://github.com/orbital18electron/SiliconMind/releases/download/v1.0.0/SiliconMind-paper.pdf) · [Release notes](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/docs/v100.md)

## Install

Use Python 3.11 or later. The core placement commands run locally without a GPU, PyTorch or OpenROAD.

```sh
python -m pip install siliconmind
siliconmind --version
```

## Run your first experiment

Generate one circuit and use the same placement seed for two algorithms. Run these commands in a writable directory.

```sh
siliconmind generate input.json --macros 24 --mode hierarchical --seed 7
siliconmind place input.json random.json --algorithm random --seed 42
siliconmind place input.json multi.json --algorithm multi --seed 42
siliconmind check multi.json
siliconmind plot multi.json placement.png
```

Compare the measurements printed by the two placement commands. Lower half-perimeter wirelength (HPWL) estimates shorter connections. Congestion estimates local routing demand, and density RMS measures how unevenly cells occupy the die. The legality check catches overlaps and out-of-bounds cells.

![SiliconMind layouts and heatmaps for five placement algorithms](https://raw.githubusercontent.com/orbital18electron/SiliconMind/v1.0.0/docs/multi.png)

## Choose a workflow

- **Classical placement** — Compare random, bottom-left, greedy, simulated annealing and multi-objective search on weighted multi-pin circuits. Use explicit seeds to repeat fixed-step experiments.
- **Graph learning** — Install `python -m pip install "siliconmind[ml]"` to train GraphSAGE models and evaluate learned move ranking. Follow the [training guide](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/docs/v05.md) to create checkpoints.
- **Interactive workbench** — Install `python -m pip install "siliconmind[workbench]"` for the local server. Build the frontend separately with Node.js 22 from the [matching source archive](https://github.com/orbital18electron/SiliconMind/releases/download/v1.0.0/siliconmind-1.0.0.tar.gz). From the unpacked directory, run `npm ci --prefix web`, `npm --prefix web run build`, then `siliconmind-web`.
- **Physical timing** — Use `siliconmind place-timing` with a mapped Yosys netlist and the [OpenROAD and Nangate45 setup](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/docs/v08.md#reproduce). Timing-aware simulated annealing is the default. The [validation study](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/docs/v098.md) compares it with three GraphSAGE hybrids.

SiliconMind is intended for research and education. Its placement metrics are estimates, and the example timing flow does not establish production signoff. External EDA tools, technology files, trained models and benchmark datasets are not bundled.

Licensed under [Apache 2.0](https://github.com/orbital18electron/SiliconMind/blob/v1.0.0/LICENSE).
