# SiliconMind architecture

## Data and computation

| Boundary | Modules under `siliconmind/` | Contract |
|---|---|---|
| Circuit inputs | `model`, `generate`, `netlist`, `dataset` | Integer geometry, weighted multi-pin nets, explicit seeds and source hashes |
| Legality and scoring | `placement`, `objective` | Touching edges are legal. Validate before measuring HPWL, routing demand and density. |
| Placement search | `classical`, `efficient`, `gasa`, `moves`, `refresh` | Fixed steps or a wall-clock budget. Search uses incremental updates. |
| Graph models | `sage`, `quality`, `directed_sage`, `repair_model`, `move_rank`, `residual`, `confidence` | Train offline and load only when requested. Keep classical search independent of PyTorch. |
| Physical evaluation | `openroad`, `timing`, `directed`, `closure` | Preserve original Yosys pin connections for export. Tcl scripts handle global routing, repair and extraction. |
| Evidence and decisions | `scale`, `selection` | Require complete matched studies, verify model and flow identity, and report paired differences. |
| Interfaces | `cli`, `launcher`, `workbench`, `plot`, `web/app/` | CLI and local API call the same solvers. Rendering never supplies objective values. |

## Two workflows

For macro placement, `generate` writes an unplaced circuit. `place` creates
a new layout with the original nets. `check` validates it. `plot` renders it.
The generic CLI defaults to random placement for baseline compatibility.
The workbench normally compares two search methods and uses random
placement as the common score reference.

For a timing study, preserve both the mapped JSON and Liberty/LEF files.
The placement graph omits information needed for a complete physical
netlist. `place-timing` obtains shared STA weights, places from a seeded
start and emits the proposed layout and OpenROAD inputs.
The benchmark commands add downstream legalization, clock construction,
routing and timing checks. A legal rectangle placement alone says nothing
about site alignment or timing closure.

## Storage and trust boundaries

The API binds to loopback. The frontend is a static Next.js export.
Run history and imports live in `runs/workbench/` by default. Study
directories such as `runs/v098/` contain settings, model fingerprints,
summaries and reports. Use a fresh directory for each benchmark.
Use `siliconmind-web --runs PATH --static PATH` to separate data from
the interface build. Back up local results independently of Git.

Use trusted EDA binaries and platform scripts. The local server is intended
for a single user. It has no multi-user authentication. Do not expose it
to a public network. Keep placement data, model weights and tool installations
outside distribution archives.

## Extending the project

Add objective tests with a hand-computed example and verify incremental
updates against full rescoring. Preserve net pin membership and record
seeds. For a new solver, compare against a matched classical baseline using
the same data, starting layout and budget. Add a new study identifier
when a flow changes. Existing studies check Tcl and library hashes, so
changing those inputs can invalidate historical training labels.
