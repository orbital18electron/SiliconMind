"""GraphSAGE predicts whether a challenger beats the weighted HPWL choice."""

import json
from dataclasses import replace
from math import isfinite, log
from statistics import fmean

import torch
from torch import nn

from .directed_sage import encode, topology
from .model import Circuit
from .move_rank import MoveRank, features, outcome
from .netlist import digest
from .placement import validate
from .residual import Predictor
from .trajectory import SEEDS, STAGES

CALIBRATION = {"arbiter", "distance"}
TEST = {"mac8", "timer"}


class Challenger(MoveRank):
    def __init__(self):
        super().__init__()
        self.head = nn.Linear(16, 8)
        self.register_buffer("cutoff", torch.tensor(0.0))


def contrasts(rows):
    """Compare each alternative to the cheapest destination, including an intercept."""
    base = min(range(len(rows)), key=lambda i: rows[i][-1])
    vectors = []
    for row in rows:
        delta = [a - b for a, b in zip(row, rows[base], strict=True)]
        delta[-1] *= 10
        vectors.append(delta + [1.0])
    return base, vectors


def decide(base, logits, cutoff):
    challenger = max(
        (i for i in range(len(logits)) if i != base), key=logits.__getitem__
    )
    return challenger if logits[challenger] > cutoff else base


class LivePredictor(Predictor):
    def __init__(self, model, c, topo):
        super().__init__(model, c, topo)
        self.cutoff = model.cutoff.item()
        self.suggested = 0

    def __call__(self, src, moves, nets, layout):
        rows = features(self.c, src, moves, nets, layout, weighted=True)
        base, vectors = contrasts(rows)
        coeff = self.coeff[src.name]
        logits = [sum(a * b for a, b in zip(v, coeff, strict=True)) for v in vectors]
        self.suggested += int(decide(base, logits, 0.0) != base)
        choice = decide(base, logits, self.cutoff)
        self.overrides += int(choice != base)
        return moves[choice]


def report(groups, bases, choices):
    gains = []
    wins = losses = top = 0
    gaps = []
    for rows, b, p in zip(groups, bases, choices, strict=True):
        best = max(rows, key=outcome)
        top += int(outcome(rows[p]) == outcome(best))
        gaps.append(1000 * (best["setup_ns"] - rows[p]["setup_ns"]))
        if p != b:
            gains.append(1000 * (rows[p]["setup_ns"] - rows[b]["setup_ns"]))
            wins += int(outcome(rows[p]) > outcome(rows[b]))
            losses += int(outcome(rows[p]) < outcome(rows[b]))
    return {
        "overrides": len(gains),
        "improved": wins,
        "worsened": losses,
        "top": top,
        "setup_gap_ps": fmean(gaps),
        "gain_ps": sum(gains) / len(groups),
    }


def split(name):
    if name in CALIBRATION:
        return "calibration"
    return "test" if name in TEST else "fit"


def read_groups(root, config):
    data = json.loads((root / "summary.json").read_text())
    cfg = data["settings"]
    if (
        cfg["source"] != config["training"]
        or tuple(cfg["seeds"]) != SEEDS
        or tuple(cfg["stages"]) != STAGES
        or cfg["designs"] != config["training_designs"]
        or any(
            cfg[k] != config[k]
            for k in ("flow", "closure", "version", "platform", "setup_margin_ns")
        )
    ):
        raise ValueError("Mismatched live trajectory source or flow")
    rows = data["rows"]
    expected = {
        f"{name}-{seed}-{phase}"
        for name in cfg["designs"]
        for seed in SEEDS
        for phase in range(len(STAGES))
    }
    for j in range(0, len(rows), 3):
        group = rows[j : j + 3]
        r = group[0]
        start = r["start"]
        if (
            start not in expected
            or not STAGES[r["phase"]] <= r["fraction"] < 1
            or start != f"{r['design']}-{r['seed']}-{r['phase']}"
            or len({(v["x"], v["y"]) for v in group}) != 3
        ):
            raise ValueError("Invalid trajectory group")
        expected.remove(start)
        for k, v in enumerate(group):
            if (
                any(
                    v[key] != r[key]
                    for key in ("start", "design", "seed", "phase", "fraction", "cell")
                )
                or v["folder"] != f"{start}-{k}"
                or "error" in v
                or not all(
                    isfinite(v[key]) for key in ("overflow", "setup_ns", "hold_ns")
                )
            ):
                raise ValueError("Unmatched trajectory labels")
        yield group
    if expected:
        raise ValueError("Incomplete trajectory set")


def train(root, lib, config):
    graphs, edges, indices, inputs, bases, groups = [], [], [], [], [], []
    offset = 0
    for group in read_groups(root, config):
        r = group[0]
        c = Circuit.load(root / (r["start"] + ".json"))
        i = r["cell"]
        if not 0 <= i < len(c.macros):
            raise ValueError("Invalid recorded cell")
        src = c.macros[i]
        moves = [replace(src, x=v["x"], y=v["y"]) for v in group]
        for m in moves:
            if m == src:
                raise ValueError("Unchanged live move")
            validate(replace(c, macros=c.macros[:i] + (m,) + c.macros[i + 1 :]))
        nets = [
            n
            for n in c.nets
            if len(n.pins) <= 64 and any(p.macro == src.name for p in n.pins)
        ]
        base, vec = contrasts(
            features(c, src, moves, nets, {m.name: m for m in c.macros}, weighted=True)
        )
        x, e = encode(c, topology((root / r["folder"] / "chip.v").read_text(), c, lib))
        graphs.append(x)
        edges.append(e + offset)
        indices.append(i + offset)
        offset += len(x)
        groups.append(group)
        inputs.append(vec)
        bases.append(base)
    x = torch.cat(graphs)
    edge = torch.cat(edges, dim=1)
    z = torch.tensor(inputs)
    parts = {
        k: [i for i, g in enumerate(groups) if split(g[0]["design"]) == k]
        for k in ("fit", "calibration", "test")
    }
    pairs = [
        (i, j)
        for i in parts["fit"]
        for j in range(3)
        if outcome(groups[i][j]) != outcome(groups[i][bases[i]])
    ]
    if not pairs or not all(parts.values()):
        raise ValueError("Expected live fit, calibration and test groups")
    y = torch.tensor(
        [float(outcome(groups[i][j]) > outcome(groups[i][bases[i]])) for i, j in pairs]
    )
    a, b = zip(*pairs, strict=True)
    torch.manual_seed(96)
    model = Challenger()
    opt = torch.optim.Adam(model.parameters(), lr=0.006, weight_decay=0.001)

    def predict():
        return (model(x, edge)[indices, None, :] * z).sum(-1)

    for _ in range(50):
        logits = predict()
        loss = nn.functional.binary_cross_entropy_with_logits(
            logits[list(a), list(b)], y
        )
        opt.zero_grad()
        loss.backward()
        opt.step()
    model.eval()
    with torch.no_grad():
        logits = predict()
        model.cutoff.copy_(
            threshold(
                logits[parts["calibration"]], [bases[i] for i in parts["calibration"]]
            )
        )
        test = parts["test"]
        g = [groups[i] for i in test]
        base = [bases[i] for i in test]
        stats = {
            "seed": 96,
            "labels": digest(root / "summary.json"),
            "groups": {k: len(v) for k, v in parts.items()},
            "pairs": len(pairs),
            "positive": int(y.sum()),
            "threshold": model.cutoff.sigmoid().item(),
            "calibration": sorted(CALIBRATION),
            "test": sorted(TEST),
            "hpwl": report(g, base, base),
        }
        for name, cut in (("ungated", 0.0), ("gated", model.cutoff.item())):
            stats[name] = report(
                g, base, [decide(bases[i], logits[i].tolist(), cut) for i in test]
            )
    return model, stats


def threshold(logits, bases):
    """Target the strongest tenth of calibration proposals, with a 0.55 score floor."""
    challengers = logits.clone()
    challengers[torch.arange(len(bases)), bases] = -torch.inf
    return torch.quantile(challengers.max(dim=1).values, 0.9).clamp_min(log(55 / 45))


class FirstOverride(LivePredictor):
    """Observe the first intervention on a fresh seeded search."""

    event = None

    def __call__(self, src, moves, nets, layout):
        choice = super().__call__(src, moves, nets, layout)
        if self.event is None and self.overrides:
            base, _ = contrasts(
                features(self.c, src, moves, nets, layout, weighted=True)
            )
            self.event = (
                replace(self.c, macros=tuple(layout.values())),
                moves[base],
                choice,
            )
        return choice


def audit(output, study, trajectories, binary, platform, jobs):
    """Measure both branches of the first gated intervention per held-out trajectory."""
    import shutil
    import subprocess

    from . import closure, hybrid, repair_model
    from .directed import initial
    from .directed_sage import library
    from .openroad import PLATFORM, SCRIPT, write_origins

    cfg = json.loads((study / "settings.json").read_text())
    if (
        jobs < 1
        or cfg["live"]["labels"] != digest(trajectories / "summary.json")
        or cfg["version"]
        != subprocess.check_output([binary, "-version"], text=True).strip()
        or cfg["platform"] != {k: digest(platform / k) for k in PLATFORM}
        or cfg["closure"] != digest(closure.CLOSE)
        or cfg["flow"] != digest(SCRIPT)
    ):
        raise ValueError("Mismatched audit inputs")
    torch.set_num_threads(1)
    model = Challenger()
    guide = repair_model.RepairSAGE()
    for obj, key in ((model, "live"), (guide, "repair")):
        path = study / (key + ".json")
        if digest(path) != cfg["model_hashes"][key]:
            raise ValueError("Audit requires frozen model checkpoints")
        obj.load_state_dict(
            {k: torch.tensor(v) for k, v in json.loads(path.read_text()).items()}
        )
        obj.eval()
    output.mkdir(parents=True)
    lib = library(platform / PLATFORM[2])
    rows = []
    skipped = []
    for name in sorted(TEST):
        home = trajectories / (name + "-estimate")
        # Net weights are constant for the whole design. DFS replaces every coordinate.
        c = Circuit.load(trajectories / f"{name}-{SEEDS[0]}-0.json")
        sta = [(n.weight - 1) / 3 for n in c.nets]
        topo = topology((home / "chip.v").read_text(), c, lib)
        for seed in range(969, 981):
            start = initial(c, seed)
            priority = hybrid.priorities(
                start, sta, repair_model.infer(guide, start, topo)[0]
            )
            probe = FirstOverride(model, start, topo)
            hybrid.search(start, seed, priority, None, probe)
            if probe.event is None:
                skipped.append([name, seed])
                continue
            frame, base, pick = probe.event
            for method, m in (("hpwl", base), ("live", pick)):
                folder = output / f"{name}-{seed}-{method}"
                folder.mkdir()
                for f in ("chip.v", "geometry.tcl", "pins.tcl", "constraints.sdc"):
                    shutil.copyfile(home / f, folder / f)
                alt = replace(
                    frame,
                    macros=tuple(m if p.name == m.name else p for p in frame.macros),
                )
                validate(alt)
                write_origins(folder, alt)
                rows.append(
                    {
                        "folder": folder.name,
                        "design": name,
                        "seed": seed,
                        "method": method,
                        "cell": m.name,
                        "x": m.x,
                        "y": m.y,
                    }
                )
    closure.evaluate(
        output, rows, binary, platform, jobs, margin=cfg["setup_margin_ns"]
    )
    results = {
        "study": digest(study / "settings.json"),
        "skipped": skipped,
        "rows": rows,
    }
    if rows:
        pairs = [rows[i : i + 2] for i in range(0, len(rows), 2)]
        results["comparison"] = report(pairs, [0] * len(pairs), [1] * len(pairs))
    (output / "summary.json").write_text(json.dumps(results, indent=2))
