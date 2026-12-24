# Does learned move ranking improve timing-aware simulated annealing?

*SiliconMind · Preliminary research manuscript · v0.9.9*

## Abstract

We evaluated whether GraphSAGE guidance improves cell placement under
fixed search time. An exploratory comparison on three ISCAS’89 designs
found mean post-repair setup gains of 105 and 110 ps for two rankers
at 4.5 seconds. On four additional, smaller designs the same rankers
changed mean slack by −0.29 and +1.23 ps. All four finalists closed
10 of 20 starts per budget on the additional designs. Detailed routing
of a preselected subset favored the learned methods on average, with
one seed per design. The results support keeping timing-weighted
simulated annealing as the default and retaining the learned methods
for targeted experiments.

## 1. Research question

A learned search policy spends time scoring moves. An indexed classical
solver can spend that time evaluating additional proposals. We ask
whether learned guidance improves the final physical outcome enough
to justify that cost on circuits excluded from training.

Earlier [ablation experiments](v062.md) found that retrying proposals
increased legality for both random and learned targets. In the later
[equal-time synthetic experiment](v064.md), GraphSAGE-guided search
improved the objective by 8.48% over its predecessor. Its paired gain
against indexed adaptive annealing was −1.02%, with a 95% interval of
−2.38% to +0.06%. These results motivate a strong classical comparator
and physical timing measurements. The synthetic score combines HPWL,
routing demand and density. It cannot be converted to timing slack.

## 2. Methods

Timing SA increases the weights of nets on estimated critical paths.
The [repair hybrid](v093.md) uses learned cell priorities.
[MoveRank](v094.md) compares candidate destinations using supervision
from post-repair timing. [Residual SAGE](v095.md) learns a bounded
correction to a wirelength heuristic. [Live SAGE](v096.md) learns
from search trajectories and selectively overrides the heuristic.
The exploratory study included all five methods. The subsequent
validation used the four preselected finalists, excluding Live SAGE.

We used [LogikBench ISCAS’89 sequential designs](https://github.com/zeroasiccorp/logikbench/blob/58539b81d9c622a6b55a4cabde5d6b1288b9fe1e/logikbench/benchmarks/iscas89/README.md)
mapped with Yosys 0.72 to Nangate45 typical, 22% target utilization
and a 1 ns clock. OpenROAD e1af4a192d performed legalization, clock tree
synthesis, global routing and incremental repair. The primary endpoint
was worst setup slack after repair. Higher is better. Closure required
nonnegative setup and hold slack and zero routing overflow. At detailed
routing we required zero final routing rule violations.

Experiments ran on Apple M1 arm64, macOS 27.3, Python 3.11.15.
The single-threaded placement budget used a monotonic wall clock
(`perf_counter`) and included weighting, inference, refresh and search.
Training, the common STA estimate, warm-up and downstream OpenROAD jobs
were excluded. Each design and seed had a common start and shuffled
method order. Full blocks were repeated for overruns above 2%.

| Study | Designs | Cells | Seeds | Placements |
|---|---|---:|---|---:|
| [Exploration](v097.md) | s35932, s38417, s38584 | 5,559–7,796 | 72–74 | 90 |
| [Validation](v098.md) | s5378, s9234, s13207, s15850 | 604–1,991 | 75–79 | 160 |

Both studies used 1.5 and 4.5 s budgets. Shared model hashes were
identical. We subtracted Timing SA slack from each matched result and
resampled seed differences within fixed designs 10,000 times, weighting
designs equally. The reported intervals describe variation across starts.

## 3. Results

Mean paired gain over Timing SA in picoseconds, with 95% bootstrap intervals.

| Method | Exploration, 4.5 s | Validation, 1.5 s | Validation, 4.5 s |
|---|---:|---:|---:|
| Repair | +24.4 [−120.6, +169.5] | +7.69 [−3.30, +20.33] | +7.01 [−0.73, +14.45] |
| MoveRank | +105.1 [+19.8, +210.2] | +6.97 [−1.76, +15.39] | −0.29 [−13.73, +13.22] |
| Residual | +110.2 [+34.7, +209.0] | −1.86 [−11.57, +9.07] | +1.23 [−10.12, +13.44] |
| Live | +100.3 [−11.7, +212.4] | — | — |

The exploratory long-budget mean for Residual depended strongly on
s38584. Excluding that design reduced the mean gain to approximately
3 ps. All 90 exploratory placements missed setup. On the four
validation circuits, Repair led the global mean at both budgets.
All six validation intervals included zero. Every finalist closed
s5378 and s9234 at every start and missed setup on s13207 and s15850.

### Detailed routing

We routed the 4.5 s placements for seed 75 on all four validation
circuits and used OpenRCX parasitics for timing. This re-evaluated 16
existing placements. Each solver led on one design. All routes passed
hold and had zero final reported routing violations.

| Solver | Same-seed global mean (ps) | Extracted mean (ps) | Closed |
|---|---:|---:|---:|
| Timing SA | −200.92 | −280.23 | 2/4 |
| Repair | −182.02 | −255.81 | 2/4 |
| MoveRank | −179.92 | −252.46 | 2/4 |
| Residual | −174.90 | −249.84 | 2/4 |

Residual led on this seed before extraction as well. Comparing the
single-seed extraction with the full five-seed global average would
mix two effects, the chosen start and the change in timing model.

## 4. Interpretation and limitations

The [selection rule](v098.md#decision-rule) required a positive lower
interval bound and a majority of design wins at each budget, alongside
closure, hold and routing safeguards and improved mean extracted slack.
No challenger met the complete rule. Timing SA therefore remains the
default. A failure to establish superiority does not prove equivalence.

The evidence concerns a single benchmark family, process library, clock
constraint and machine. Circuit size and design identity changed together.
The intervals omit uncertainty over new designs and have no correction
for multiple comparisons. Wall-clock budgets introduce variability.
Downstream repair can change rankings, and these experiments do not
isolate the causal contribution of message passing. The flow lacks
industrial multi-corner signoff and the extraction subset has only four
paired starts.

## 5. Reproduction and next study

The [architecture guide](architecture.md) describes the interfaces.
The [exploration](v097.md#reproduce) and [validation](v098.md#reproduce-the-validation)
protocols document input hashes, commands, model provenance and
per-design results. Raw runs and checkpoints remain local. The next
study should freeze a new circuit family, include both small and large
designs, and extract multiple seeds selected before observing outcomes.
Report end-to-end cost alongside fixed placement time.
