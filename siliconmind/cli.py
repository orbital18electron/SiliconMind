from argparse import ArgumentParser
from pathlib import Path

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
    commands = parser.add_subparsers(dest="command", required=True)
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
        if name == "place":
            cmd.add_argument(
                "--algorithm", choices=(*ALGORITHMS, "gasa"), default="random"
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
                from .learning import predict, train
            except ModuleNotFoundError as exc:
                if exc.name != "torch":
                    raise
                parser.error(
                    "Install the ML extra with python -m pip install -e '.[ml]'"
                )
            if args.command == "train-sage":
                train(args.source, args.output, args.seed, args.epochs)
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

            compare(c, args.seed, args.output, weights, args.checkpoint)
            return
        if args.command == "place":
            if args.algorithm == "gasa":
                import json

                from .gasa import load_guide, optimize

                if not args.checkpoint:
                    parser.error("GASA requires --checkpoint")
                if args.trace and args.trace.resolve() == args.output.resolve():
                    parser.error("Use a distinct trace path")
                if args.output.resolve() == args.checkpoint.resolve():
                    parser.error("Keep the checkpoint separate from placement output")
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
    except (ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
