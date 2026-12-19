# Placement baseline

## Geometry and objective

The JSON document contains integer die width and height, a macros array and a
nets array. Each macro has a unique name, width, height and lower-left x and y
(null before placement). Each net stores a positive weight and an array of pins.
A pin names its macro and adds offsets dx and dy to its origin, including edges.

For each net, take the extrema of its absolute pin coordinates. Its contribution
is weight × ((max x − min x) + (max y − min y)). Sum once per net, retaining all
pins in that hyperedge. For pins (1,1), (7,0) and (2,6), a weight of two gives
24 die units. HPWL estimates wiring demand and omits obstacles, layer choices
and detailed routing. The plotted spokes meet at pin centroids for readability.

## Sampling and limits

The generator creates two nets per macro with two to five distinct macros per
net, limited by group size. Pins use integer centers. Random nets draw globally.
Clustered nets choose four-macro groups with probability 0.8 and otherwise
draw globally. Hierarchical nets choose groups of four, sixteen or all macros
with probabilities 0.5, 0.25 and 0.25. Groups follow macro order. Singleton
tails fall back to global sampling. Small designs can collapse these levels.

For the random baseline, placement starts over from scratch in descending area order. Each macro gets
500 uniformly sampled integer origins within the die. Touching edges are legal.
A failed search can miss feasible packings. Legality checking is quadratic in
macro count. Orientation is fixed. No blockages, halos or fixed terminals yet.

## Comparison protocol

Freeze input JSON and record the revision, Python version and both seeds. Compare
a classical placer against the random baseline on identical inputs. Report
legality rate, median HPWL on paired legal runs, and elapsed CPU or wall time
with the timing method stated. Retain failed runs. Separate plotting and file
I/O from algorithm timing. Evaluate real benchmarks before drawing conclusions
about physical designs.
