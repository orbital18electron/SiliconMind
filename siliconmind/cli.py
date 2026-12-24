import subprocess
from argparse import ArgumentParser
from pathlib import Path

from . import __version__
from .benchmark import benchmark
from .classical import ALGORITHMS, solve
from .dataset import build_dataset, verify_dataset
from .generate import MODES, generate
from .model import Circuit
from .netlist import convert
from .objective import DEFAULT, Grid, check_weights
from .placement import validate


def weight_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--weights",
        type=float,
        nargs=3,
        metavar=("HPWL", "CONGESTION", "DENSITY"),
        default=DEFAULT,
        help="Relative weights for multi, GASA and comparison scores (default 0.5 0.3 0.2)",
    )


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(prog="siliconmind")
    parser.add_argument(
        "--version", action="version", version=f"SiliconMind {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    from . import selection
    from .openroad import METHODS

    timing_place = commands.add_parser(
        "place-timing",
        help="Place a mapped Nangate45 design using the timing default or a finalist",
    )
    timing_place.add_argument("source", type=Path)
    timing_place.add_argument("output", type=Path)
    timing_place.add_argument("--top", required=True)
    timing_place.add_argument("--seed", required=True, type=int)
    timing_place.add_argument("--seconds", type=float, default=1.5)
    timing_place.add_argument(
        "--algorithm", choices=selection.METHODS, default=selection.DEFAULT
    )
    timing_place.add_argument("--models", type=Path, default=Path("runs/v098/4.5"))
    timing_place.add_argument("--platform", type=Path, default=Path("runs/orfs"))
    timing_place.add_argument(
        "--binary", type=Path, default=Path("runs/v08-tools/env/bin/openroad")
    )

    for cmd, desc in [
        ("benchmark-098", "Validate four timing finalists and extract the first seed"),
        ("report-098", "Select a timing solver from matched held-out results"),
        ("benchmark-097", "Run matched placement searches at multiple budgets"),
        ("report-097", "Combine matched global-route studies across budgets"),
        ("audit-096", "Measure the first approved override on fresh held-out seeds"),
        ("prepare-096", "Measure decisions during repair-hybrid search"),
        ("benchmark-096", "Compare confidence-gated live GraphSAGE with four solvers"),
        ("report-096", "Rebuild paired live trajectory comparisons"),
        ("detail-096", "Extract live study placements"),
        (
            "benchmark-095",
            "Compare bounded residual ranking against Timing SA and both hybrids",
        ),
        ("report-095", "Rebuild residual ranking statistics"),
        ("detail-095", "Extract paired residual ranking cases"),
        ("prepare-094", "Measure three post-repair alternatives per training start"),
        ("benchmark-094", "Compare move ranking, repair hybrid and Timing SA"),
        ("report-094", "Rebuild matched move ranking comparisons"),
        ("detail-094", "Extract matched move ranking placements"),
        ("prepare-093", "Expand training and measure paired timing repair changes"),
        ("benchmark-093", "Compare repair hybrid with Timing SA and GraphSAGE"),
        ("report-093", "Recompute hybrid statistics"),
        ("detail-093", "Extract matched hybrid study placements"),
        ("report-092", "Rebuild matched before and after repair intervals"),
        ("prepare-092", "Build post-global-route training labels from v0.9.1"),
        ("benchmark-092", "Compare electrical GraphSAGE after post-route repair"),
        ("detail-092", "Route and extract all methods for selected design/seed pairs"),
        ("prepare-091", "Repair and globally route previous training placements"),
        ("benchmark-091", "Train directed GraphSAGE and compare equal-time placements"),
        ("report-091", "Rebuild global-route summary and paired intervals"),
    ]:
        advanced = commands.add_parser(cmd, help=desc)
        advanced.add_argument("output", type=Path)
        if cmd in ("benchmark-098", "report-098"):
            advanced.add_argument("--prior", type=Path, default=Path("runs/v097"))
        if cmd in (
            "report-098",
            "report-091",
            "report-092",
            "report-093",
            "report-094",
            "report-095",
            "report-097",
            "report-096",
        ):
            continue
        advanced.add_argument(
            "--binary", type=Path, default=Path("runs/v08-tools/env/bin/openroad")
        )
        advanced.add_argument("--platform", type=Path, default=Path("runs/orfs"))
        advanced.add_argument("--jobs", type=int, default=3)
        if cmd == "audit-096":
            advanced.add_argument("--study", type=Path, default=Path("runs/v096"))
            advanced.add_argument(
                "--trajectories", type=Path, default=Path("runs/v096-training")
            )
        elif cmd == "prepare-096":
            advanced.add_argument(
                "--source", type=Path, default=Path("runs/v093-training")
            )
            advanced.add_argument(
                "--design",
                action="append",
                nargs=2,
                required=True,
                metavar=("TOP", "YOSYS_JSON"),
            )
        elif cmd == "prepare-094":
            advanced.add_argument(
                "--source", type=Path, default=Path("runs/v093-training")
            )
        elif cmd in ("prepare-092", "prepare-093"):
            if cmd == "prepare-093":
                advanced.add_argument(
                    "--design",
                    dest="expand",
                    action="append",
                    nargs=2,
                    required=True,
                    metavar=("TOP", "YOSYS_JSON"),
                )
            advanced.add_argument(
                "--source", type=Path, default=Path("runs/v091-training")
            )
        elif cmd in (
            "detail-092",
            "detail-093",
            "detail-094",
            "detail-095",
            "detail-096",
        ):
            advanced.add_argument(
                "--design",
                action="append",
                nargs=2,
                required=True,
                metavar=("TOP", "SEED_OR_ALL"),
            )
        elif cmd == "prepare-091":
            advanced.add_argument(
                "--studies",
                type=Path,
                nargs="+",
                default=[Path("runs/v08"), Path("runs/v09")],
            )
        else:
            advanced.add_argument(
                "--design",
                action="append",
                nargs=2,
                required=True,
                metavar=("TOP", "YOSYS_JSON"),
            )
            if cmd in ("benchmark-096", "benchmark-097"):
                advanced.add_argument(
                    "--trajectories", type=Path, default=Path("runs/v096-training")
                )
            if cmd in (
                "benchmark-094",
                "benchmark-095",
                "benchmark-096",
                "benchmark-097",
                "benchmark-098",
            ):
                advanced.add_argument(
                    "--moves", type=Path, default=Path("runs/v094-training")
                )
            advanced.add_argument(
                "--training",
                type=Path,
                default=Path(
                    "runs/v093-training"
                    if cmd
                    in (
                        "benchmark-093",
                        "benchmark-094",
                        "benchmark-095",
                        "benchmark-098",
                        "benchmark-097",
                        "benchmark-096",
                    )
                    else "runs/v092-training"
                    if cmd == "benchmark-092"
                    else "runs/v091-training"
                ),
            )
            if cmd in ("benchmark-097", "benchmark-098"):
                advanced.add_argument(
                    "--seconds", type=float, nargs="+", default=[1.5, 4.5]
                )
            else:
                advanced.add_argument("--seconds", type=float, default=1.5)
            advanced.add_argument(
                "--seeds",
                nargs="+",
                type=int,
                default=list(range(75, 80))
                if cmd == "benchmark-098"
                else [72, 73, 74]
                if cmd == "benchmark-097"
                else list(range(67, 72))
                if cmd == "benchmark-096"
                else list(range(62, 67))
                if cmd == "benchmark-095"
                else list(range(57, 62))
                if cmd == "benchmark-094"
                else list(range(52, 57))
                if cmd == "benchmark-093"
                else list(range(47, 52))
                if cmd == "benchmark-092"
                else [42, 43, 44, 45, 46],
            )
    paired = commands.add_parser(
        "report-09", help="Recompute paired timing effects from a completed study"
    )
    paired.add_argument("output", type=Path)
    timed = commands.add_parser(
        "benchmark-09", help="Equal-time timing-aware placement and OpenROAD evaluation"
    )
    timed.add_argument("output", type=Path)
    timed.add_argument(
        "--design",
        action="append",
        nargs=2,
        required=True,
        metavar=("TOP", "YOSYS_JSON"),
    )
    timed.add_argument("--binary", default="openroad")
    timed.add_argument("--platform", type=Path, default=Path("runs/orfs"))
    timed.add_argument(
        "--quality", type=Path, default=Path("runs/v063-graph/quality.json")
    )
    timed.add_argument("--training", type=Path, default=Path("runs/v08"))
    timed.add_argument("--seeds", nargs="+", type=int, default=[42, 43, 44])
    timed.add_argument("--seconds", type=float, default=1.5)
    timed.add_argument("--period", type=float, default=1.0)
    timed.add_argument("--jobs", type=int, default=1)
    timed.add_argument("--repair", action="store_true")
    physical = commands.add_parser(
        "openroad",
        help="Legalize, synthesize clocks, route and time mapped Nangate45 designs",
    )
    physical.add_argument("output", type=Path)
    physical.add_argument(
        "--design",
        action="append",
        nargs=2,
        metavar=("TOP", "YOSYS_JSON"),
        required=True,
    )
    physical.add_argument("--platform", type=Path, default=Path("runs/orfs"))
    physical.add_argument("--binary", default="openroad")
    physical.add_argument(
        "--quality", type=Path, default=Path("runs/v063-graph/quality.json")
    )
    physical.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    physical.add_argument("--seeds", nargs="+", type=int, default=[42, 43, 44])
    physical.add_argument(
        "--steps", type=int, default=60, help="Outer proposals per cell"
    )
    physical.add_argument(
        "--period", type=float, default=1.0, help="Clock period in ns"
    )
    physical.add_argument("--jobs", type=int, default=1)
    quality = commands.add_parser(
        "train-quality", help="Fit legal relocation score changes"
    )
    quality.add_argument("source", type=Path)
    quality.add_argument("output", type=Path)
    quality.add_argument("--seed", type=int, default=42)
    quality.add_argument("--epochs", type=int, default=150)
    quality.add_argument(
        "--local",
        action="store_true",
        help="Disable graph embeddings for the feature-only control",
    )
    study = commands.add_parser(
        "benchmark-063",
        help="Compare move quality prediction with direct scoring and prior searches",
    )
    study.add_argument("--quality", type=Path, required=True)
    study.add_argument("--local", type=Path, required=True)
    ab = commands.add_parser(
        "ablate", help="Separate GASA guidance and search mechanics"
    )
    fast = commands.add_parser(
        "benchmark-064",
        help="Compare indexed and batched GASA under equal CPU wall time",
    )
    fast.add_argument("--quality", type=Path, required=True)
    fast.set_defaults(timed=True, workers=1)
    for experiment in (study, ab, fast):
        experiment.add_argument("output", type=Path)
        experiment.add_argument("--external", type=Path, nargs="+", default=[])
        experiment.add_argument("--starts", type=int, default=3)
        experiment.add_argument(
            "--trials", type=int, default=4 if experiment is ab else 2
        )
        experiment.add_argument(
            "--sizes", type=int, nargs="+", default=[16, 32, 64, 112]
        )
        if experiment is fast:
            continue
        experiment.add_argument("--ensemble", type=Path, required=True)
        experiment.add_argument("--workers", type=int, default=1)
        experiment.add_argument(
            "--timed",
            action="store_true",
            help="Run serial equal-time comparisons instead of fixed steps",
        )
    study_cmd = commands.add_parser(
        "benchmark-061", help="Compare GASA revisions with matched steps and time"
    )
    study_cmd.add_argument("output", type=Path)
    study_cmd.add_argument(
        "--checkpoint", type=Path, required=True, help="Original greedy GraphSAGE model"
    )
    study_cmd.add_argument(
        "--ensemble", type=Path, required=True, help="v0.6.1 multi-objective ensemble"
    )
    study_cmd.add_argument("--external", type=Path, nargs="+", default=[])
    study_cmd.add_argument("--sizes", type=int, nargs="+", default=[16, 32, 64, 112])
    study_cmd.add_argument("--trials", type=int, default=4)
    study_cmd.add_argument("--ms-per-cell", type=float, default=3)
    exp = commands.add_parser(
        "benchmark-gasa", help="Compare classical, adaptive and guided searches"
    )
    exp.add_argument("output", type=Path)
    exp.add_argument("--checkpoint", type=Path, required=True)
    exp.add_argument("--sizes", nargs="+", type=int, default=[24, 64, 100])
    exp.add_argument("--trials", type=int, default=3)
    exp.add_argument("--external", nargs="+", type=Path, default=[])
    weight_options(exp)
    train_cmd = commands.add_parser(
        "train-sage", help="Learn normalized cell movements from the v0.4 dataset"
    )
    train_cmd.add_argument("source", type=Path)
    train_cmd.add_argument("output", type=Path)
    train_cmd.add_argument(
        "--ensemble",
        action="store_true",
        help="Train three models from multi-objective labels for GASA v0.6.1",
    )
    train_cmd.add_argument("--seed", type=int, default=42)
    train_cmd.add_argument("--epochs", type=int, default=150)
    pred = commands.add_parser(
        "predict-sage",
        help="Export embeddings and move suggestions from a legal placement",
    )
    pred.add_argument("source", type=Path)
    pred.add_argument("checkpoint", type=Path)
    pred.add_argument("output", type=Path)
    net = commands.add_parser(
        "import-yosys", help="Convert mapped Yosys JSON using LEF dimensions"
    )
    net.add_argument("source", type=Path)
    net.add_argument("output", type=Path)
    net.add_argument("--lef", type=Path, required=True)
    net.add_argument("--top", required=True)
    net.add_argument("--utilization", type=float, default=0.22)
    verify = commands.add_parser(
        "verify-dataset",
        help="Recompute saved placement labels and check file integrity",
    )
    verify.add_argument("source", type=Path)
    ds = commands.add_parser("dataset", help="Create a new labeled dataset directory")
    ds.add_argument("output", type=Path)
    ds.add_argument("--sizes", type=int, nargs="+", default=[24, 64, 100])
    ds.add_argument(
        "--count",
        type=int,
        default=10,
        help="Synthetic circuits per size and mode, 0 for imports only",
    )
    ds.add_argument("--seed", type=int, default=7)
    ds.add_argument("--placement-seed", type=int, default=42)
    ds.add_argument("--imports", type=Path, nargs="+", default=[])
    ds.add_argument(
        "--methods",
        choices=ALGORITHMS,
        nargs="+",
        default=ALGORITHMS,
        help="Start with random for score normalization",
    )
    bench = commands.add_parser(
        "benchmark", help="Compare all placers and write per-run CSV"
    )
    weight_options(bench)
    bench.add_argument("output", type=Path)
    bench.add_argument("--sizes", nargs="+", type=int, default=[24, 64, 100])
    bench.add_argument("--trials", type=int, default=10)
    for name in ("generate", "place", "check", "plot", "compare"):
        cmd = commands.add_parser(name)
        if name in ("place", "compare"):
            weight_options(cmd)
            cmd.add_argument(
                "--checkpoint", type=Path, help="GraphSAGE weights for GASA"
            )
        if name == "compare":
            cmd.add_argument(
                "--ensemble", type=Path, help="Include GASA v0.6.1 in the plot"
            )
        if name == "place":
            cmd.add_argument(
                "--algorithm",
                choices=(*ALGORITHMS, "gasa", "gasa-061", "gasa-063", "gasa-064"),
                default="random",
            )

            cmd.add_argument(
                "--trace", type=Path, help="New JSON file for GASA history"
            )
        if name == "generate":
            cmd.add_argument("--macros", type=int, default=24)
            cmd.add_argument("--mode", choices=MODES, default="hierarchical")
        else:
            cmd.add_argument("source", type=Path)
        if name != "check":
            cmd.add_argument("output", type=Path)
        if name in ("generate", "place", "compare"):
            cmd.add_argument("--seed", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        weights = tuple(getattr(args, "weights", DEFAULT))
        check_weights(weights)
        if args.command in ("place-timing", "benchmark-098", "report-098"):
            action = {
                "place-timing": selection.place_timing,
                "benchmark-098": selection.benchmark,
                "report-098": selection.report,
            }[args.command]
            action(**{k: v for k, v in vars(args).items() if k != "command"})
            return
        if args.command in ("benchmark-097", "report-097"):
            from . import scale

            if args.command == "report-097":
                scale.report(args.output)
            else:
                scale.benchmark(
                    **{k: v for k, v in vars(args).items() if k != "command"}
                )
            return
        if args.command in (
            "report-092",
            "report-093",
            "report-094",
            "report-095",
            "report-096",
        ):
            from .directed import report as closure_report

            closure_report(args.output)
            return
        if args.command in {
            "audit-096",
            "prepare-096",
            "benchmark-096",
            "detail-096",
            "benchmark-095",
            "detail-095",
            "prepare-094",
            "benchmark-094",
            "detail-094",
            "prepare-092",
            "benchmark-092",
            "detail-092",
            "prepare-093",
            "benchmark-093",
            "detail-093",
        }:
            from . import closure, directed

            kwargs = {k: v for k, v in vars(args).items() if k != "command"}
            if args.command == "audit-096":
                from .confidence import audit

                audit(**kwargs)
            elif args.command == "prepare-096":
                from .trajectory import prepare

                prepare(**kwargs)
            elif args.command == "benchmark-096":
                directed.benchmark(**kwargs)
            elif args.command == "prepare-094":
                from .alternatives import prepare

                prepare(**kwargs)
            elif args.command == "benchmark-095":
                directed.benchmark(**kwargs, residual_mode=True)
            elif args.command == "benchmark-094":
                directed.benchmark(**kwargs)
            elif args.command == "benchmark-093":
                directed.benchmark(**kwargs, repair_mode=True)
            elif args.command == "prepare-093":
                from .hybrid import SETUP_MARGIN

                closure.prepare(**kwargs, margin=SETUP_MARGIN)
            elif args.command == "benchmark-092":
                directed.benchmark(**kwargs, closure_mode=True)
            elif args.command == "prepare-092":
                closure.prepare(**kwargs)
            else:
                closure.detail(**kwargs)
            return
        if args.command in {"prepare-091", "benchmark-091", "report-091"}:
            from . import directed

            action = {
                "prepare-091": directed.training_routes,
                "benchmark-091": directed.benchmark,
                "report-091": directed.report,
            }[args.command]
            action(**{k: v for k, v in vars(args).items() if k != "command"})
            return
        if args.command == "report-09":
            from .timing import report

            report(args.output)
            return
        if args.command == "benchmark-09":
            from .timing import study as timing_study

            timing_study(**{k: v for k, v in vars(args).items() if k != "command"})
            return
        if args.command == "openroad":
            from .openroad import study as route_study

            route_study(
                args.output,
                [(name, Path(path)) for name, path in args.design],
                args.platform,
                args.binary,
                args.quality,
                args.methods,
                args.seeds,
                args.steps,
                args.period,
                args.jobs,
            )
            return
        if args.command == "train-quality":
            from .quality import train_quality

            train_quality(
                args.source, args.output, args.seed, args.epochs, local=args.local
            )
            return
        if args.command in ("ablate", "benchmark-063", "benchmark-064"):
            from .ablation import ablate

            ablate(
                args.output,
                args.quality if args.command == "benchmark-064" else args.ensemble,
                tuple(args.external),
                tuple(args.sizes),
                args.trials,
                args.starts,
                args.workers,
                args.timed,
                fast=args.command == "benchmark-064",
                quality=(args.quality, args.local)
                if args.command == "benchmark-063"
                else None,
            )
            return
        if args.command == "benchmark-061":
            from .study import study

            study(
                args.output,
                args.checkpoint,
                args.ensemble,
                tuple(args.external),
                tuple(args.sizes),
                args.trials,
                args.ms_per_cell,
            )
            return
        if args.command == "benchmark-gasa":
            from .experiment import experiment

            experiment(
                args.output,
                args.checkpoint,
                tuple(args.sizes),
                args.trials,
                tuple(args.external),
                weights,
            )
            return
        if args.command in ("train-sage", "predict-sage"):
            try:
                from .learning import predict, train, train_ensemble
            except ModuleNotFoundError as exc:
                if exc.name != "torch":
                    raise
                parser.error(
                    "Install the ML extra with python -m pip install -e '.[ml]'"
                )
            if args.command == "train-sage":
                trainer = train_ensemble if args.ensemble else train
                trainer(args.source, args.output, args.seed, args.epochs)
            else:
                predict(args.source, args.checkpoint, args.output)
            return
        if args.command == "import-yosys":
            convert(args.source, args.lef, args.top, args.output, args.utilization)
            return
        if args.command == "verify-dataset":
            verify_dataset(args.source)
            return
        if args.command == "dataset":
            build_dataset(
                args.output,
                tuple(args.sizes),
                args.count,
                args.seed,
                args.placement_seed,
                tuple(args.imports),
                tuple(args.methods),
            )
            return
        if args.command == "benchmark":
            benchmark(args.output, tuple(args.sizes), args.trials, weights)
            return
        if args.command == "generate":
            generate(args.macros, args.mode, args.seed).save(args.output)
            return
        c = Circuit.load(args.source)
        if args.command == "compare":
            from .plot import compare

            compare(c, args.seed, args.output, weights, args.checkpoint, args.ensemble)
            return
        if args.command == "place":
            if args.algorithm in ("gasa", "gasa-061", "gasa-063", "gasa-064"):
                import json

                from .gasa import load_guide, optimize

                if not args.checkpoint:
                    parser.error("GASA requires --checkpoint")
                if args.trace and args.trace.resolve() == args.output.resolve():
                    parser.error("Use a distinct trace path")
                if args.output.resolve() == args.checkpoint.resolve():
                    parser.error("Keep the checkpoint separate from placement output")
                if args.algorithm in ("gasa-063", "gasa-064"):
                    from .efficient import efficient
                    from .moves import ranked
                    from .quality import load_quality

                    if weights != DEFAULT:
                        parser.error(
                            "Move quality requires the default objective weights"
                        )
                    search = ranked if args.algorithm == "gasa-063" else efficient
                    c, controller = search(c, args.seed, load_quality(args.checkpoint))
                elif args.algorithm == "gasa-061":
                    from .refresh import improved, load_ensemble

                    c, controller = improved(
                        c, args.seed, load_ensemble(args.checkpoint), weights
                    )
                else:
                    c, controller = optimize(
                        c, args.seed, load_guide(args.checkpoint), weights
                    )
                validate(c)
                if args.trace:
                    with args.trace.open("x") as stream:
                        json.dump(controller.history, stream, indent=2)
                print(
                    f"Guided: {controller.guided} proposed, {controller.guided_legal} legal, {controller.guided_accepted} accepted"
                )
            else:
                if args.trace or args.checkpoint:
                    parser.error("--trace and --checkpoint require --algorithm gasa")
                c = solve(c, args.seed, args.algorithm, weights)
        validate(c)
        if args.command == "place":
            c.save(args.output)
        elif args.command == "plot":
            from .plot import render

            render(c, args.output)
        values = Grid(c).metrics()
        print(
            f"Legal placement | {len(c.macros)} macros | {len(c.nets)} nets | HPWL {values.hpwl:g} | Hotspot demand {values.congestion:.4f} | Density RMS {values.density:.2%}"
        )
    except ModuleNotFoundError as e:
        if e.name != "torch":
            raise
        parser.error("Install the ml extra for GraphSAGE")
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
