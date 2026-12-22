# SiliconMind roadmap

- **0.1** — Model circuits, generate synthetic hypergraphs and measure legal random placements.
- **0.2** — Compare bottom-left, greedy and annealing on identical inputs. See [results](docs/v02.md).
- **0.3** — Optimize wirelength, routing demand and density. See [results](docs/v03.md).
- **0.4** — Build labeled datasets and import mapped Yosys netlists with LEF sizes. See the [walkthrough](docs/v04.md).
- **0.5** — Learn greedy displacements with GraphSAGE. See [evaluation](docs/v05.md).
- **0.6** — Evaluate Graph-Assisted Adaptive Simulated Annealing (GASA). See [results](docs/v06.md).
- **0.6.1** — Refresh predictions, screen guided moves for legality and compare both GASA versions under matched budgets. See [study](docs/v061.md).
- **0.6.2** — Separate the contributions of learned targets, retries, confidence, refreshes and ensemble size. See [ablations](docs/v062.md).
- **0.6.3** — Learn to rank legal moves with GraphSAGE and compare with direct scoring. See [results](docs/v063.md).
- **0.6.4** — Index legal space, batch predictions and measure adaptive guidance under equal runtime. See [results](docs/v064.md).
- **0.7** — Run a local FastAPI and Next.js workbench for placement, heatmaps, move predictions and saved comparisons. See the [guide](docs/v07.md).
- **0.8** — Route mapped placements with OpenROAD, extract parasitics and compare setup and hold timing. See the [study](docs/v08.md).
- **0.9** — Compare timing-aware SA, GraphSAGE and timing repair under equal search budgets. See the [benchmark](docs/v09.md).
- **0.9.1** — Train direction-aware GraphSAGE on Liberty features and benchmark five methods across 75 placements. See the [validation study](docs/v091.md).
- **0.9.2** — Model fixed ports and Liberty pin arcs, reroute after timing repair and compare extracted timing. See the [study](docs/v092.md).
- **0.9.3** — Learn setup and hold changes from repair and compare hybrid optimization with matched classical search. See the [benchmark](docs/v093.md).
- **0.9.4** — Rank legal moves from measured post-repair timing and benchmark equal-time placement. See the [results](docs/v094.md).
- **1.0** — Prepare a public release and preliminary research paper.
