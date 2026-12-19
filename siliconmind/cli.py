from argparse import ArgumentParser
from pathlib import Path

from .benchmark import benchmark
from .classical import ALGORITHMS, solve
from .generate import MODES, generate
from .model import Circuit
from .objective import DEFAULT, Grid, check_weights
from .placement import validate


def weight_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--weights",
        type=float,
        nargs=3,
        metavar=("HPWL", "CONGESTION", "DENSITY"),
        default=DEFAULT,
        help="Relative weights for multi and comparison scores (default 0.5 0.3 0.2)",
    )


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(prog="siliconmind")
    commands = parser.add_subparsers(dest="command", required=True)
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
        if name == "place":
            cmd.add_argument("--algorithm", choices=ALGORITHMS, default="random")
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
        if args.command == "benchmark":
            benchmark(args.output, tuple(args.sizes), args.trials, weights)
            return
        if args.command == "generate":
            generate(args.macros, args.mode, args.seed).save(args.output)
            return
        c = Circuit.load(args.source)
        if args.command == "compare":
            from .plot import compare

            compare(c, args.seed, args.output, weights)
            return
        if args.command == "place":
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
