from argparse import ArgumentParser
from pathlib import Path

from .generate import MODES, generate
from .model import Circuit
from .placement import hpwl, place, validate


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(prog="siliconmind")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "place", "check", "plot"):
        cmd = commands.add_parser(name)
        if name == "generate":
            cmd.add_argument("--macros", type=int, default=24)
            cmd.add_argument("--mode", choices=MODES, default="hierarchical")
        else:
            cmd.add_argument("source", type=Path)
        if name != "check":
            cmd.add_argument("output", type=Path)
        if name in ("generate", "place"):
            cmd.add_argument("--seed", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            generate(args.macros, args.mode, args.seed).save(args.output)
            return
        c = Circuit.load(args.source)
        if args.command == "place":
            c = place(c, args.seed)
        validate(c)
        if args.command == "place":
            c.save(args.output)
        elif args.command == "plot":
            from .plot import render

            render(c, args.output)
        print(
            f"Legal placement | {len(c.macros)} macros | {len(c.nets)} nets | HPWL {hpwl(c):g}"
        )
    except (ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
