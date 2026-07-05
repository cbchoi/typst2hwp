"""Command-line interface: ``typst2hwp input.typ [-o output.hwpx]``."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, convert_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="typst2hwp",
        description="Convert a subset of Typst markup to a Hancom HWPX (.hwpx) file.",
    )
    parser.add_argument("input", help="path to the input .typ file")
    parser.add_argument(
        "-o",
        "--output",
        help="path to the output .hwpx file "
        "(default: input filename with a .hwpx extension)",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    args = parser.parse_args(argv)

    if not os.path.isfile(args.input):
        print(f"error: input file not found: {args.input}", file=sys.stderr)
        return 1

    output = args.output or (os.path.splitext(args.input)[0] + ".hwpx")
    try:
        convert_file(args.input, output)
    except Exception as exc:  # pragma: no cover - top-level guard
        print(f"error: conversion failed: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
